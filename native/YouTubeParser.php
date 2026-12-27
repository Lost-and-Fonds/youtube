<?php

declare(strict_types=1);

namespace YouTube\Native;

use DOMDocument;
use DOMXPath;
use RuntimeException;

final class YouTubeParser
{
    private const ATOM_NAMESPACE = 'http://www.w3.org/2005/Atom';
    private const YOUTUBE_NAMESPACE = 'http://www.youtube.com/xml/schemas/2015';

    /** @return list<array{id: string, title: string, published: string, channel: string}> */
    public function feed(string $xml, string $channelId): array
    {
        self::assertChannelId($channelId);

        if (stripos($xml, '<!doctype') !== false) {
            throw new RuntimeException('feed declarations with document types are rejected');
        }

        $document = new DOMDocument();

        $loaded = $xml !== '' && $document->loadXML($xml, LIBXML_NONET | LIBXML_NO_XXE | LIBXML_NOERROR | LIBXML_NOWARNING);

        if (! $loaded) {
            throw new RuntimeException('the feed could not be parsed');
        }

        if ($document->doctype !== null) {
            throw new RuntimeException('feed declarations with document types are rejected');
        }

        $root = $document->documentElement;

        if ($root === null || $root->namespaceURI !== self::ATOM_NAMESPACE || $root->localName !== 'feed') {
            throw new RuntimeException('the feed root element is invalid');
        }

        $xpath = new DOMXPath($document, false);
        $xpath->registerNamespace('atom', self::ATOM_NAMESPACE);
        $xpath->registerNamespace('yt', self::YOUTUBE_NAMESPACE);

        $feedChannelId = $xpath->evaluate('string(/atom:feed/yt:channelId)');

        // YouTube also emits the channel suffix without the UC prefix at
        // the feed root. Entries must still carry the full requested ID.
        if (! in_array($feedChannelId, [$channelId, substr($channelId, 2)], true)
            || $xpath->evaluate('count(/atom:feed/yt:channelId)') !== 1.0) {
            throw new RuntimeException('the feed channel identity does not match the requested channel');
        }

        $items = [];
        $seenIds = [];

        foreach ($xpath->query('/atom:feed/atom:entry') ?: [] as $entry) {
            if (! $entry instanceof \DOMElement) {
                continue;
            }

            $videoId = $xpath->evaluate('string(yt:videoId)', $entry);
            $entryChannelId = $xpath->evaluate('string(yt:channelId)', $entry);
            $title = $xpath->evaluate('string(atom:title)', $entry);
            $published = $xpath->evaluate('string(atom:published)', $entry);

            if (! is_string($videoId) || ! self::isVideoId($videoId) || $entryChannelId !== $channelId
                || $xpath->evaluate('count(yt:videoId)', $entry) !== 1.0 || $xpath->evaluate('count(yt:channelId)', $entry) !== 1.0) {
                throw new RuntimeException('an entry failed video or channel validation');
            }

            if (! is_string($title) || trim($title) === '' || ! is_string($published) || trim($published) === '') {
                throw new RuntimeException('an entry is missing a title or published date');
            }

            if (isset($seenIds[$videoId])) {
                throw new RuntimeException('the feed contains duplicate video identifiers');
            }

            $seenIds[$videoId] = true;
            $items[] = ['id' => $videoId, 'title' => $title, 'published' => $published, 'channel' => $channelId];
        }

        return $items;
    }

    /** @return array{title: string, description: string, formats: array<int, array{format_id: string, height: int, url: string, ext: string, size: int, modified: string}>} */
    public function player(string $html, string $videoId, string $channelId): array
    {
        self::assertVideoId($videoId);
        self::assertChannelId($channelId);

        $response = self::extractPlayerResponse($html);

        [$title, $description] = self::details($response, $videoId, $channelId);
        $streams = $response['streamingData'] ?? null;
        $formats = is_array($streams) ? ($streams['formats'] ?? null) : null;

        if (($formats === null || $formats === []) && ! empty($streams['adaptiveFormats'])) {
            return ['title' => $title, 'description' => $description, 'formats' => []];
        }

        if (! is_array($formats) || ! array_is_list($formats) || $formats === []) {
            throw new RuntimeException('the video has no progressive formats');
        }

        return ['title' => $title, 'description' => $description, 'formats' => self::formats($formats, false)];
    }

    public function adaptive(string $document, string $videoId, string $channelId): array
    {
        self::assertVideoId($videoId);
        self::assertChannelId($channelId);
        $response = json_decode($document, true, flags: JSON_THROW_ON_ERROR);
        [$title, $description] = self::details($response, $videoId, $channelId);
        $formats = $response['streamingData']['adaptiveFormats'] ?? null;

        if (! is_array($formats) || ! array_is_list($formats)) {
            throw new RuntimeException('missing adaptive formats');
        }

        return ['title' => $title, 'description' => $description, 'formats' => self::formats($formats, true)];
    }

    private static function details(array $response, string $videoId, string $channelId): array
    {
        $playability = $response['playabilityStatus'] ?? null;

        if (($playability['status'] ?? null) === 'LOGIN_REQUIRED') {
            throw new \DomainException('authentication required');
        }

        if (! is_array($playability) || ($playability['status'] ?? null) !== 'OK') {
            throw new RuntimeException('the video is not playable');
        }

        $details = $response['videoDetails'] ?? null;

        if (! is_array($details) || ($details['videoId'] ?? null) !== $videoId || ($details['channelId'] ?? null) !== $channelId) {
            throw new RuntimeException('the video identity does not match the request');
        }

        $title = $details['title'] ?? null;
        $description = $details['shortDescription'] ?? null;

        if (! is_string($title) || trim($title) === '' || ! is_string($description)) {
            throw new RuntimeException('the video title or description is missing');
        }

        if (($details['isLiveContent'] ?? false) !== false) {
            throw new RuntimeException('live content is unsupported');
        }

        return [$title, $description];
    }

    private static function formats(array $formats, bool $adaptive): array
    {
        $eligible = [];
        $seenItags = [];

        foreach ($formats as $format) {
            if (! is_array($format)) {
                continue;
            }

            if (isset($format['signatureCipher']) || isset($format['cipher']) || isset($format['drmFamilies'])) {
                continue;
            }

            $url = $format['url'] ?? null;
            $mimeType = $format['mimeType'] ?? null;
            $itag = $format['itag'] ?? null;
            $height = $format['height'] ?? null;
            $contentLength = $format['contentLength'] ?? null;
            $lastModified = $format['lastModified'] ?? null;

            if (! is_string($url) || ! self::isDirectUrl($url)) {
                continue;
            }

            $audio = false;

            if ($adaptive) {
                if (! is_string($mimeType) || isset($format['audioTrack']) || ($format['isDrc'] ?? false) !== false) {
                    continue;
                }

                $audio = $mimeType === 'audio/mp4; codecs="mp4a.40.2"';

                if ($audio) {
                    $height = 0;
                } elseif (preg_match('/^video\/mp4; codecs="avc1\.[0-9a-fA-F]{6}"$/D', $mimeType) !== 1) {
                    continue;
                }
            } elseif (! self::isMuxedMp4($mimeType)) {
                continue;
            }

            if (! is_int($itag) || $itag <= 0 || ! is_int($height) || (! $audio && $height <= 0)) {
                continue;
            }

            if (! is_string($contentLength) || ! is_string($lastModified)
                || ! self::isDecimalString($contentLength) || ! self::isDecimalString($lastModified)) {
                continue;
            }

            if (isset($seenItags[$itag])) {
                throw new RuntimeException('the format list contains duplicate itags');
            }

            $seenItags[$itag] = true;
            $eligible[] = [
                'format_id' => (string) $itag,
                'height' => $height,
                'url' => $url,
                'ext' => $audio ? 'm4a' : 'mp4',
                'size' => (int) $contentLength,
                'modified' => $lastModified,
            ];
        }

        if ($eligible === []) {
            throw new RuntimeException('the video has no eligible formats');
        }

        return $eligible;
    }

    /** @return array<array-key, mixed> */
    private static function extractPlayerResponse(string $html): array
    {
        $match = preg_match('/<script\b[^>]*>\s*var\s+ytInitialPlayerResponse\s*=\s*(?=\{)/', $html, $matches, PREG_OFFSET_CAPTURE);

        if ($match !== 1) {
            throw new RuntimeException('the page does not embed a player response');
        }

        $start = $matches[0][1] + strlen($matches[0][0]);
        $length = strlen($html);

        $depth = 0;
        $inString = false;
        $quote = '';
        $escaped = false;

        for ($index = $start; $index < $length; $index++) {
            $character = $html[$index];

            if ($inString) {
                if ($escaped) {
                    $escaped = false;

                    continue;
                }

                if ($character === '\\') {
                    $escaped = true;

                    continue;
                }

                if ($character === $quote) {
                    $inString = false;
                }

                continue;
            }

            if ($character === '"' || $character === "'") {
                $inString = true;
                $quote = $character;

                continue;
            }

            if ($character === '{') {
                $depth++;

                continue;
            }

            if ($character === '}') {
                $depth--;

                if ($depth === 0) {
                    $end = $index + 1;
                    $tail = ltrim(substr($html, $end));

                    if (! str_starts_with($tail, ';')) {
                        throw new RuntimeException('the player response assignment is malformed');
                    }

                    $decoded = json_decode(substr($html, $start, $end - $start), true, 512, JSON_THROW_ON_ERROR);

                    if (! is_array($decoded)) {
                        throw new RuntimeException('the player response is not an object');
                    }

                    return $decoded;
                }
            }
        }

        throw new RuntimeException('the player response is truncated');
    }

    private static function assertChannelId(string $channelId): void
    {
        if (preg_match('/^UC[A-Za-z0-9_-]{22}$/D', $channelId) !== 1) {
            throw new RuntimeException('the channel identifier is invalid');
        }
    }

    private static function assertVideoId(string $videoId): void
    {
        if (! self::isVideoId($videoId)) {
            throw new RuntimeException('the video identifier is invalid');
        }
    }

    private static function isVideoId(string $videoId): bool
    {
        return preg_match('/^[A-Za-z0-9_-]{11}$/D', $videoId) === 1;
    }

    private static function isDecimalString(string $value): bool
    {
        return (int) $value > 0 && (string) (int) $value === $value;
    }

    private static function isDirectUrl(string $url): bool
    {
        // Accept only the canonical playback shape. The host independently
        // requires a pinned origin; this check does not confer authority.
        return preg_match('~\Ahttps://(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+googlevideo\.com/videoplayback\?[^#\x00-\x20]+\z~', $url) === 1;
    }

    private static function isMuxedMp4(mixed $mimeType): bool
    {
        if (! is_string($mimeType) || $mimeType === '') {
            return false;
        }

        $parameters = array_map(static fn(string $parameter): string => trim($parameter), explode(';', $mimeType));

        if ($parameters[0] !== 'video/mp4') {
            return false;
        }

        $codecs = null;

        foreach (array_slice($parameters, 1) as $parameter) {
            if (str_starts_with($parameter, 'codecs=') && preg_match('/^codecs="(.*)"$/', $parameter, $matches) === 1) {
                $codecs = $matches[1];

                break;
            }
        }

        if ($codecs === null) {
            return false;
        }

        $tokens = array_map(static fn(string $token): string => trim($token), explode(',', $codecs));

        return array_any($tokens, static fn(string $token): bool => str_starts_with($token, 'avc1.'))
            && array_any($tokens, static fn(string $token): bool => str_starts_with($token, 'mp4a.'));
    }
}
