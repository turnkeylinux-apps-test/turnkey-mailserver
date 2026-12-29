# resolver of this machine: public resolvers are refused by the block lists
dns {
    nameserver = ["127.0.0.1:5335"];
    timeout = 2s;
    sockets = 16;
    retransmits = 3;
}
# only this machine is trusted: a router may show visitors with a LAN address
local_addrs = ["127.0.0.0/8", "::1"];
