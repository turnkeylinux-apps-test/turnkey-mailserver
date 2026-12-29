WEBMIN_FW_TCP_INCOMING = 22 25 80 143 443 465 587 993 4190 12321 12322

# attachments of 35 MB, 50 MB once encoded in the message
PHP_UPLOAD_MAX_FILESIZE = 35M
PHP_POST_MAX_SIZE = 40M
PHP_MEMORY_LIMIT = 256M

include $(FAB_PATH)/common/mk/turnkey/lamp.mk
include $(FAB_PATH)/common/mk/turnkey.mk
