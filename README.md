# pywmspro

An asynchronous Python library for the WAREMA WMS WebControl pro API. It
discovers destinations, rooms and scenes, reads destination status, and sends
actions and scene commands. It is also used by the
[Home Assistant WMS WebControl pro integration](https://www.home-assistant.io/integrations/wmspro/).

## Requirements and installation

- Python 3.10 or later
- Network access to a WMS WebControl pro

```sh
pip install pywmspro
```

See [USAGE.md](USAGE.md) for a read-only discovery example and commands for
actions and scenes. Sending actions or activating scenes operates real devices.

## Development

Run the unit tests from a checkout using [uv](https://docs.astral.sh/uv/):

```sh
uv run python -m unittest discover -s tests -v
```

The tests use simulated responses and do not send commands to a WebControl.

## References

- [WAREMA WMS WebControl pro API manual](https://media.warema.com/dokumente/anleitungen-handbuecher/966664/warema_2064534_alhb_de_v0.pdf)
- [Apache License 2.0](LICENSE)
