"""``click.IPAddress`` converts strings into :mod:`ipaddress` objects.

It can restrict the IP version, parse CIDR networks (``network=True``) and
optionally reject networks with host bits set (``strict=True``, the default).
Invalid values fail with ``BadParameter``; surrounding whitespace is not
stripped. It works with ``multiple``, ``nargs`` and string defaults.
"""

import ipaddress

import pytest

import click
from click.testing import CliRunner


def _cmd(type_, **kwargs):
    @click.command()
    @click.option("--ip", type=type_, **kwargs)
    def cli(ip):
        click.echo(repr(ip))

    return cli


# --- Addresses are converted to ipaddress objects ---------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("10.0.0.1", ipaddress.IPv4Address("10.0.0.1")),
        ("::1", ipaddress.IPv6Address("::1")),
    ],
)
def test_converts_addresses(text, expected):
    result = click.IPAddress().convert(text, None, None)
    assert result == expected
    assert type(result) is type(expected)


def test_existing_objects_pass_through():
    addr = ipaddress.IPv4Address("10.0.0.1")
    assert click.IPAddress().convert(addr, None, None) is addr
    net = ipaddress.IPv4Network("10.0.0.0/24")
    assert click.IPAddress(network=True).convert(net, None, None) is net


def test_default_instance():
    assert isinstance(click.IP_ADDRESS, click.IPAddress)
    assert click.IP_ADDRESS.convert("::1", None, None) == ipaddress.IPv6Address("::1")


# --- Version restriction -----------------------------------------------------


def test_version_4_rejects_ipv6():
    r = CliRunner().invoke(_cmd(click.IPAddress(version=4)), ["--ip", "::1"])
    assert r.exit_code == 2
    assert "'::1' is not a valid IPv4 address." in r.output


def test_version_6_rejects_ipv4():
    r = CliRunner().invoke(_cmd(click.IPAddress(version=6)), ["--ip", "10.0.0.1"])
    assert r.exit_code == 2
    assert "'10.0.0.1' is not a valid IPv6 address." in r.output


@pytest.mark.parametrize(
    ("version", "text"), [(4, "10.0.0.1"), (6, "::1")]
)
def test_version_accepts_matching(version, text):
    result = click.IPAddress(version=version).convert(text, None, None)
    assert result.version == version


@pytest.mark.parametrize("version", [5, 0, "4", 4.5, True])
def test_invalid_version_raises(version):
    with pytest.raises(ValueError):
        click.IPAddress(version=version)


def test_version_applies_to_objects():
    with pytest.raises(click.BadParameter):
        click.IPAddress(version=6).convert(
            ipaddress.IPv4Address("10.0.0.1"), None, None
        )


# --- Network mode ------------------------------------------------------------


def test_network_conversion():
    t = click.IPAddress(network=True)
    result = t.convert("10.0.0.0/24", None, None)
    assert result == ipaddress.IPv4Network("10.0.0.0/24")
    assert isinstance(t.convert("fd00::/8", None, None), ipaddress.IPv6Network)


def test_bare_address_becomes_host_network():
    t = click.IPAddress(network=True)
    assert t.convert("10.0.0.1", None, None) == ipaddress.IPv4Network("10.0.0.1/32")
    assert t.convert("::1", None, None) == ipaddress.IPv6Network("::1/128")


def test_network_version_message():
    r = CliRunner().invoke(
        _cmd(click.IPAddress(version=4, network=True)), ["--ip", "fd00::/8"]
    )
    assert r.exit_code == 2
    assert "'fd00::/8' is not a valid IPv4 network." in r.output


# --- Strict host-bit checking ------------------------------------------------


def test_strict_rejects_host_bits():
    r = CliRunner().invoke(_cmd(click.IPAddress(network=True)), ["--ip", "10.0.0.1/24"])
    assert r.exit_code == 2
    assert "'10.0.0.1/24' has host bits set." in r.output


def test_non_strict_masks_host_bits():
    t = click.IPAddress(network=True, strict=False)
    assert t.convert("10.0.0.1/24", None, None) == ipaddress.IPv4Network("10.0.0.0/24")


def test_strict_accepts_clean_network_and_bare_address():
    t = click.IPAddress(network=True)
    assert t.convert("10.0.0.0/24", None, None) == ipaddress.IPv4Network("10.0.0.0/24")
    assert t.convert("10.0.0.1/32", None, None) == ipaddress.IPv4Network("10.0.0.1/32")


# --- Metavar and info dict ---------------------------------------------------


def test_metavar_and_help():
    r = CliRunner().invoke(_cmd(click.IPAddress()), ["--help"])
    assert "--ip IP" in r.output
    r = CliRunner().invoke(_cmd(click.IPAddress(network=True)), ["--help"])
    assert "--ip IP_NETWORK" in r.output


def test_info_dict():
    info = click.IPAddress(version=6, network=True, strict=False).to_info_dict()
    assert info["param_type"] == "IPAddress"
    assert info["version"] == 6
    assert info["network"] is True
    assert info["strict"] is False
    default = click.IPAddress().to_info_dict()
    assert (default["version"], default["network"], default["strict"]) == (
        None,
        False,
        True,
    )


# --- Invalid input and whitespace -------------------------------------------


def test_invalid_address_message():
    r = CliRunner().invoke(_cmd(click.IPAddress()), ["--ip", "300.1.1.1"])
    assert r.exit_code == 2
    assert "'300.1.1.1' is not a valid IP address." in r.output


def test_invalid_network_message():
    r = CliRunner().invoke(_cmd(click.IPAddress(network=True)), ["--ip", "10.0.0.0/33"])
    assert r.exit_code == 2
    assert "'10.0.0.0/33' is not a valid IP network." in r.output


@pytest.mark.parametrize("text", [" 10.0.0.1", "10.0.0.1 ", "10.0.0.1\n", ""])
@pytest.mark.parametrize("network", [False, True])
def test_whitespace_and_empty_rejected(text, network):
    with pytest.raises(click.BadParameter):
        click.IPAddress(network=network).convert(text, None, None)


def test_address_object_rejected_networks_object_when_not_network():
    with pytest.raises(click.BadParameter):
        click.IPAddress().convert(ipaddress.IPv4Network("10.0.0.0/24"), None, None)


# --- Interactions: multiple, nargs, defaults ---------------------------------


def test_multiple():
    r = CliRunner().invoke(
        _cmd(click.IPAddress(), multiple=True), ["--ip", "10.0.0.1", "--ip", "::1"]
    )
    assert r.exit_code == 0
    assert r.output.strip() == (
        "(IPv4Address('10.0.0.1'), IPv6Address('::1'))"
    )


def test_multiple_reports_bad_value():
    r = CliRunner().invoke(
        _cmd(click.IPAddress(), multiple=True), ["--ip", "10.0.0.1", "--ip", "nope"]
    )
    assert r.exit_code == 2
    assert "'nope' is not a valid IP address." in r.output


def test_nargs_2():
    r = CliRunner().invoke(_cmd(click.IPAddress(), nargs=2), ["--ip", "10.0.0.1", "::1"])
    assert r.exit_code == 0
    assert r.output.strip() == "(IPv4Address('10.0.0.1'), IPv6Address('::1'))"


def test_string_default_is_converted():
    r = CliRunner().invoke(_cmd(click.IPAddress(), default="10.0.0.1"), [])
    assert r.exit_code == 0
    assert r.output.strip() == "IPv4Address('10.0.0.1')"


def test_string_default_network_strict_error():
    r = CliRunner().invoke(
        _cmd(click.IPAddress(network=True), default="10.0.0.1/24"), []
    )
    assert r.exit_code == 2
    assert "has host bits set." in r.output


def test_argument_usage():
    @click.command()
    @click.argument("net", type=click.IPAddress(network=True))
    def cli(net):
        click.echo(repr(net))

    r = CliRunner().invoke(cli, ["192.168.0.0/16"])
    assert r.output.strip() == "IPv4Network('192.168.0.0/16')"
