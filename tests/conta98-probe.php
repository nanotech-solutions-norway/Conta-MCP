<?php
declare(strict_types=1);
// Synthetic paths are supplied exclusively by the temporary-directory test.
foreach (['Config', 'WriteKillSwitch', 'WriteDispatchPermit', 'WriteExecutionLedger'] as $type) {
    require $argv[1] . '/app/' . $type . '.php';
}
$path = $argv[2];
if ($argv[3] === 'switch') {
    $switch = new WriteKillSwitch(new Config(['write_kill_switch_path' => $path]));
    try {
        $switch->assertActionOpen('synthetic');
        echo "open";
    } catch (RuntimeException $e) {
        echo $e->getMessage();
    }
    exit;
}
$suffix = $argv[4] ?? 'base';
$key = 'synthetic-key-' . $suffix;
$nonce = 'synthetic-nonce-' . ($argv[5] ?? $suffix);
$authorization = 'synthetic-authorization-' . ($argv[6] ?? $suffix);
$permit = new WriteDispatchPermit('synthetic', 'POST', '/synthetic', 'synthetic-org',
    hash('sha256', 'synthetic'), $key, 'synthetic-approval', $nonce,
    $authorization, 'synthetic-policy', 'synthetic-release');
try {
    $ledger = new WriteExecutionLedger($path);
    $ledger->reserve($permit);
    if (in_array($argv[3], ['verified', 'failed'], true)) {
        $ledger->complete($key, $argv[3] === 'verified');
    }
    echo "reserved";
} catch (RuntimeException $e) {
    echo $e->getMessage();
}
