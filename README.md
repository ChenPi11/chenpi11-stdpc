# ChenPi11's PC configs

## Build

Requirements:

- `make`: GNU Make
- `cc`: C pre processor
- `sed`: Stream editor

```shell
make -j$(nproc)
```

## Install

Install everything available by default.

```shell
yes "" | ./install.sh
```

But it's not recommended. Running `./install.sh` as normal is recommended.

## Help

Use `-h` or `--help` to show help.
