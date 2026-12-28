<?php

declare(strict_types=1);

require __DIR__ . '/YouTubeParser.php';

use YouTube\Native\YouTubeParser;

try {
    if ($argc !== 3 || $argv[1] !== 'feed') {
        throw new RuntimeException('usage: parse.php feed CHANNEL_ID');
    }

    $document = stream_get_contents(STDIN);

    if ($document === false) {
        throw new RuntimeException('cannot read provider response');
    }

    $payload = (new YouTubeParser())->feed($document, $argv[2]);

    fwrite(STDOUT, json_encode($payload, JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE | JSON_THROW_ON_ERROR) . "\n");
} catch (Throwable) {
    fwrite(STDERR, "youtube native parse failed\n");

    exit(1);
}
