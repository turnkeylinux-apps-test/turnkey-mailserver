require ["vnd.dovecot.pipe", "copy", "environment", "imapsieve"];

# a message thrown away is not a good message
if environment :is "imap.mailbox" "Trash" {
    stop;
}
pipe :copy "learn" ["learn_ham"];
