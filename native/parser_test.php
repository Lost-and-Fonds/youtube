<?php

declare(strict_types=1);

// Exercise the same isolated, dependency-free parser entry point as the guest.
const CHANNEL = 'UC0123456789abcdefghijKL';
const VIDEO = 'RedVideo001';
const URL = 'https://rr1---sn-demo.googlevideo.com/videoplayback?sig=fixture';
const FORMAT = [
    'url' => URL,
    'mimeType' => 'video/mp4; codecs="avc1.42001E, mp4a.40.2"',
    'itag' => 18,
    'height' => 360,
    'contentLength' => '123456',
    'lastModified' => '1700000000000000',
];

/** @param list<string> $args */
function check(string $case, array $args, string $stdin, ?array $expected = null): void
{
    $process = proc_open([PHP_BINARY, '-n', __DIR__ . '/parse.php', ...$args], [['pipe', 'r'], ['pipe', 'w'], ['pipe', 'w']], $pipes);

    if (! is_resource($process)) {
        throw new RuntimeException('could not start the parser');
    }

    fwrite($pipes[0], $stdin);
    fclose($pipes[0]);
    $stdout = stream_get_contents($pipes[1]);
    $stderr = stream_get_contents($pipes[2]);
    fclose($pipes[1]);
    fclose($pipes[2]);
    $exit = proc_close($process);

    $passed = $expected === null
        ? $exit === 1 && $stdout === '' && $stderr === "youtube native parse failed\n"
        : $exit === 0 && $stderr === '' && json_decode($stdout, true, flags: JSON_THROW_ON_ERROR) === $expected;

    if (! $passed) {
        throw new RuntimeException("Failed: {$case} (exit {$exit})");
    }
}

function page(array $formats): string
{
    $response = [
        'playabilityStatus' => ['status' => 'OK'],
        'videoDetails' => ['videoId' => VIDEO, 'channelId' => CHANNEL, 'title' => 'A "}"', 'shortDescription' => 'Text'],
        'streamingData' => ['formats' => $formats],
    ];

    return '<script>var ytInitialPlayerResponse = ' . json_encode($response, JSON_THROW_ON_ERROR) . ';</script>';
}

$feed = ['feed', CHANNEL];
$player = ['player', VIDEO, CHANNEL];
$channel = '<yt:channelId>' . CHANNEL . '</yt:channelId>';
$video = '<yt:videoId>' . VIDEO . '</yt:videoId>';
$entry = "<entry>{$video}{$channel}<title>A &amp; B</title><published>2026-01-01T00:00:00Z</published></entry>";
$xml = '<feed xmlns="http://www.w3.org/2005/Atom" xmlns:yt="http://www.youtube.com/xml/schemas/2015">' . $channel . $entry . '</feed>';
$expected = ['id' => VIDEO, 'title' => 'A & B', 'published' => '2026-01-01T00:00:00Z', 'channel' => CHANNEL];

check('feed', $feed, $xml, [$expected]);
check('two entries', $feed, str_replace($entry, $entry . str_replace(VIDEO, 'BluVideo002', $entry), $xml), [$expected, array_replace($expected, ['id' => 'BluVideo002'])]);
check('empty channel window', $feed, str_replace($entry, '', $xml), []);

foreach ([
    'duplicate entry' => str_replace($entry, $entry . $entry, $xml),
    'duplicate video identity' => str_replace($video, $video . $video, $xml),
    'wrong channel' => str_replace(CHANNEL, 'UC0123456789abcdefghijXX', $xml),
    'wrong entry' => str_replace($entry, str_replace(CHANNEL, 'UC0123456789abcdefghijXX', $entry), $xml),
    'wrong namespace' => str_replace('schemas/2015', 'schemas/other', $xml),
    'non-Atom' => '<html/>',
    'invalid video' => str_replace(VIDEO, 'short', $xml),
    'empty title' => str_replace('A &amp; B', ' ', $xml),
    'empty published' => str_replace('2026-01-01T00:00:00Z', '', $xml),
    'DTD' => '<!DOCTYPE feed>' . $xml,
    'truncated' => substr($xml, 0, -3),
] as $name => $input) {
    check($name, $feed, $input);
}

$valid = page([FORMAT]);
$selection = [
    'title' => 'A "}"',
    'description' => 'Text',
    'formats' => [['format_id' => '18', 'height' => 360, 'url' => URL, 'ext' => 'mp4', 'size' => 123456, 'modified' => '1700000000000000']],
];
check('direct muxed format', $player, $valid, $selection);
check('duplicate itag', $player, page([FORMAT, FORMAT]));
check('mixed formats', $player, page([['signatureCipher' => 'protected'] + FORMAT, FORMAT]), $selection);
check('wrong video', $player, str_replace(VIDEO, 'BluVideo002', $valid));
check('wrong channel', $player, str_replace(CHANNEL, 'UC0123456789abcdefghijXX', $valid));
check('unplayable', $player, str_replace('"OK"', '"LOGIN_REQUIRED"', $valid));
check('invalid title', $player, str_replace('"title"', '"other"', $valid));
check('malformed assignment', $player, str_replace(';</script>', '</script>', $valid));
check('truncated page', $player, substr($valid, 0, 50));
check('no player', $player, '<html/>');
check('no video details', $player, '<script>var ytInitialPlayerResponse = {"playabilityStatus":{"status":"OK"}};</script>');

foreach ([
    'url' => [
        'https://evil.example/videoplayback?sig=x', 'http://a.googlevideo.com/videoplayback?q=x',
        'https://A.googlevideo.com/videoplayback?q=x', 'https://a.googlevideo.com:443/videoplayback?q=x',
        'https://user:token@a.googlevideo.com/videoplayback?q=x', URL . '#fragment',
        'https://a.googlevideo.com/other?q=x', 'https://a.googlevideo.com.evil.example/videoplayback?q=x',
    ],
    'mimeType' => ['video/webm; codecs="vp9, opus"', 'video/mp4; codecs="mp4a.40.2"', 'video/mp4; codecs="avc1.42001E"'],
    'itag' => [0, '18'],
    'height' => [-1, '360'],
    'contentLength' => ['0', '0123', "123\n", '99999999999999999999'],
    'lastModified' => ["1700000000\n", '0'],
    'signatureCipher' => ['protected'],
    'cipher' => ['protected'],
    'drmFamilies' => [['protected']],
] as $key => $values) {
    foreach ($values as $index => $value) {
        check("invalid {$key} #{$index}", $player, page([[$key => $value] + FORMAT]));
    }
}

foreach ([[], ['bogus'], ['feed'], ['feed', 'bad'], ['player', VIDEO], ['player', VIDEO, 'bad'], ['player', "bad\n", CHANNEL]] as $args) {
    check('invalid arguments', $args, $valid);
}

fwrite(STDOUT, "Atom, player, format and parser process cases passed\n");
