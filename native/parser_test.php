<?php

declare(strict_types=1);

// Exercise the same isolated, dependency-free Atom entry point as the guest.
const CHANNEL = 'UC0123456789abcdefghijKL';
const VIDEO = 'RedVideo001';

function check(string $case, string $stdin, ?array $expected = null): void
{
    $process = proc_open([PHP_BINARY, '-n', __DIR__ . '/parse.php', 'feed', CHANNEL], [['pipe', 'r'], ['pipe', 'w'], ['pipe', 'w']], $pipes);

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

$channel = '<yt:channelId>' . CHANNEL . '</yt:channelId>';
$video = '<yt:videoId>' . VIDEO . '</yt:videoId>';
$entry = "<entry>{$video}{$channel}<title>A &amp; B</title><published>2026-01-01T00:00:00Z</published></entry>";
$xml = '<feed xmlns="http://www.w3.org/2005/Atom" xmlns:yt="http://www.youtube.com/xml/schemas/2015">' . $channel . $entry . '</feed>';
$expected = ['id' => VIDEO, 'title' => 'A & B', 'published' => '2026-01-01T00:00:00Z', 'channel' => CHANNEL];
$short = '<yt:channelId>' . substr(CHANNEL, 2) . '</yt:channelId>';
$abbreviated = str_replace($channel . $entry, $short . $entry, $xml);
check('feed', $xml, [$expected]);
check('abbreviated feed identity', $abbreviated, [$expected]);
check('two entries', str_replace($entry, $entry . str_replace(VIDEO, 'BluVideo002', $entry), $xml), [$expected, array_replace($expected, ['id' => 'BluVideo002'])]);
check('empty channel window', str_replace($entry, '', $xml), []);

foreach ([
    'different abbreviated root' => str_replace($short, '<yt:channelId>0123456789abcdefghijXX</yt:channelId>', $abbreviated),
    'duplicate root identities' => str_replace($short, $short . $channel, $abbreviated),
    'abbreviated entry' => str_replace($channel, $short, $abbreviated),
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
    check($name, $input);
}

echo "Native Atom parser passed\n";
