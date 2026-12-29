<?php
$config['password_driver'] = 'sql';
$config['password_confirm_current'] = true;
$config['password_minimum_length'] = 8;
$config['password_algorithm'] = 'sha512-crypt';
$config['password_algorithm_prefix'] = '{SHA512-CRYPT}';
$config['password_crypt_rounds'] = 50000;
// this database user can only change passwords
$config['password_db_dsn'] = 'mysql://mailpasswd:@PASS@@localhost/postfixadmin';
$config['password_query'] = 'UPDATE mailbox SET password=%P, modified=NOW() WHERE username=%u';
