<?php

declare(strict_types=1);

require __DIR__ . '/YouTubeParser.php';

use YouTube\Native\YouTubeParser;

$mode = $argv[1] ?? '';
$arguments = array_slice($argv ?? [], 2);

$expected = match ($mode) {
    'feed' => 1,
    'player', 'adaptive' => 2,
    default => -1,
};

try {
    if ($expected === -1 || count($arguments) !== $expected) {
        throw new RuntimeException('usage: parse.php feed CHANNEL_ID | parse.php (player|adaptive) VIDEO_ID CHANNEL_ID');
    }

    $parser = new YouTubeParser();
    $document = stream_get_contents(STDIN);

    if ($document === false) {
        throw new RuntimeException('cannot read provider response');
    }

    $payload = match ($mode) {
        'feed' => $parser->feed($document, $arguments[0]),
        'player' => $parser->player($document, $arguments[0], $arguments[1]),
        'adaptive' => $parser->adaptive($document, $arguments[0], $arguments[1]),
    };

    fwrite(STDOUT, json_encode($payload, JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE | JSON_THROW_ON_ERROR) . "\n");
} catch (DomainException) {
    exit(3);
} catch (Throwable) {
    fwrite(STDERR, "youtube native parse failed\n");

    exit(1);
}
