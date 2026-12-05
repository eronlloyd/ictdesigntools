import pytest

from ictdesigntools.network.subnet import SubnetError, calculate


class TestCalculate:
    def test_ipv4_slash_24(self):
        r = calculate("192.168.1.10/24")
        assert r.version == 4
        assert r.address == "192.168.1.10"
        assert r.network == "192.168.1.0/24"
        assert r.netmask == "255.255.255.0"
        assert r.hostmask == "0.0.0.255"
        assert r.broadcast == "192.168.1.255"
        assert (r.first_host, r.last_host) == ("192.168.1.1", "192.168.1.254")
        assert r.usable_hosts == 254
        assert r.total_addresses == 256
        assert r.address_type == "Private"
        assert r.reverse_zone == "1.168.192.in-addr.arpa"
        assert r.netmask_binary == "11111111.11111111.11111111.00000000"

    @pytest.mark.parametrize(
        "query",
        ["10.1.2.3 255.255.0.0", "10.1.2.3/255.255.0.0", "10.1.2.3 /16", "  10.1.2.3/16  "],
    )
    def test_accepted_notations(self, query):
        assert calculate(query).network == "10.1.0.0/16"

    def test_slash_31_point_to_point(self):
        r = calculate("10.0.0.0/31")
        assert (r.first_host, r.last_host) == ("10.0.0.0", "10.0.0.1")
        assert r.usable_hosts == 2

    def test_bare_address_is_host_route(self):
        r = calculate("8.8.8.8")
        assert r.network == "8.8.8.8/32"
        assert r.usable_hosts == 1
        assert r.address_type == "Public"
        assert r.reverse_zone == "8.8.8.8.in-addr.arpa"

    def test_reverse_zone_rounds_to_octet(self):
        assert calculate("172.16.5.0/20").reverse_zone == "16.172.in-addr.arpa"
        assert calculate("0.0.0.0/0").reverse_zone == "in-addr.arpa"

    def test_ipv6(self):
        r = calculate("2001:db8:abcd:12::1/64")
        assert r.version == 6
        assert r.network == "2001:db8:abcd:12::/64"
        assert r.broadcast is None
        assert r.total_addresses == 2**64
        assert r.usable_hosts == 2**64
        assert r.exploded == "2001:0db8:abcd:0012:0000:0000:0000:0001"
        assert r.reverse_zone == "2.1.0.0.d.c.b.a.8.b.d.0.1.0.0.2.ip6.arpa"

    @pytest.mark.parametrize("query", ["", "   ", "300.1.1.1/24", "10.0.0.1/33", "hello", "1 2 3"])
    def test_invalid_input(self, query):
        with pytest.raises(SubnetError):
            calculate(query)


def test_calculate_takes_an_interface():
    import ipaddress

    from ictdesigntools.network.subnet import calculate

    r = calculate(ipaddress.ip_interface("10.0.0.1/24"))
    assert (r.network, r.query) == ("10.0.0.0/24", "10.0.0.1/24")
