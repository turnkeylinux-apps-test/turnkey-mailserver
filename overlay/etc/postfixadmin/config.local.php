<?php
// Settings of the TurnKey Mail Server, they win over config.inc.php
$CONF['configured'] = true;
$CONF['setup_password'] = 'disabled';
$CONF['encrypt'] = 'php_crypt:SHA512:50000:{SHA512-CRYPT}';
$CONF['admin_email'] = 'postmaster@example.com';
$CONF['default_aliases'] = array(
    'abuse' => 'postmaster@example.com',
    'hostmaster' => 'postmaster@example.com',
    'postmaster' => 'postmaster@example.com',
    'webmaster' => 'postmaster@example.com',
);
$CONF['password_validation'] = array(
    '/.{8}/' => 'password_too_short 8',
);
// 0 means no limit
$CONF['aliases'] = '0';
$CONF['mailboxes'] = '0';
$CONF['maxquota'] = '0';
$CONF['domain_quota_default'] = '0';
$CONF['quota'] = 'YES';
$CONF['quota_multiplier'] = '1048576';
$CONF['page_size'] = '50';
$CONF['fetchmail'] = 'NO';
// automatic replies are in the webmail: Settings, Vacation
$CONF['vacation'] = 'NO';
$CONF['forgotten_user_password_reset'] = false;
$CONF['emailcheck_resolve_domain'] = 'NO';
$CONF['recipient_delimiter'] = '+';
$CONF['show_undeliverable'] = 'NO';
$CONF['show_footer_text'] = 'YES';
$CONF['footer_text'] = 'Webmail';
$CONF['footer_link'] = '/';
