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
        if (preg_match('/^UC[A-Za-z0-9_-]{22}$/D', $channelId) !== 1) {
            throw new RuntimeException('the channel identifier is invalid');
        }

        if (stripos($xml, '<!doctype') !== false) {
            throw new RuntimeException('feed declarations with document types are rejected');
        }

        $document = new DOMDocument();
        $loaded = $xml !== '' && $document->loadXML($xml, LIBXML_NONET | LIBXML_NO_XXE | LIBXML_NOERROR | LIBXML_NOWARNING);

        if (! $loaded || $document->doctype !== null) {
            throw new RuntimeException('the feed could not be parsed');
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

            if (! is_string($videoId) || preg_match('/^[A-Za-z0-9_-]{11}$/D', $videoId) !== 1 || $entryChannelId !== $channelId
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
}
