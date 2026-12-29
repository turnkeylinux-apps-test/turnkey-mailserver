require "fileinto";

# marked by Rspamd
if header :is "X-Spam" "Yes" {
    fileinto "Junk";
    stop;
}
