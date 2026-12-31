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
$permit = new WriteDispatchPermit('synthetic', 'POST', '/synthetic', 'synthetic-org',
    hash('sha256', 'synthetic'), 'synthetic-key', 'synthetic-approval', 'synthetic-nonce',
    'synthetic-authorization', 'synthetic-policy', 'synthetic-release');
try {
    (new WriteExecutionLedger($path))->reserve($permit);
    echo "reserved";
} catch (RuntimeException $e) {
    echo $e->getMessage();
}
