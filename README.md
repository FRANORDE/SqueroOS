<p align="center">
  <img src="pjassets/zrinkos-banner.svg" alt="ZrinkOS" width="640">
</p>
<p align="center"><sub>(ZirinkOS is the pronounce)</sub></p>

**A self-hosted home server for your NAS.**

> **Status: pre-alpha (0.1).** There is no installable release yet. Once
> installable, ZrinkOS will run on Debian/Ubuntu under the hood like ReCasaOS -
> there is no ISO, despite the name.

ZrinkOS is a self-hosted system for a home NAS, being built on top of
[ReCasaOS](https://github.com/ReCasaOS/CasaOS) (the maintained continuation of the
frozen CasaOS project, both Apache-2.0). The goal is a box that is simple on first
boot and deep when you need it:

- **A profile chosen at first boot** — *Simple* (dashboard + app tiles), *Pro*
  (storage, pools, snapshots and native packages first), *DIY* (start from zero
  with a config file).
- **Native packages in the Pro profile** — apt/dnf/pacman/AUR packages and systemd
  services get the same tiles, updates, backups and health checks as containers.
- **An app catalogue that is data, not a gate** — several stores by default, any
  store can be added or removed, every entry is validated, and the catalogue is
  signed.

None of these features are implemented yet. The repository currently holds the
foundation: the starter app store and its build tooling.

## Repository layout

| Path | What it is |
|---|---|
| `store/` | Starter app store: compose cards + build script producing `store.zip` |
| `agent/NOTES.md` | Project memory: current state, decisions, open problems |
| `assets/` | Brand icons: `zrinkos.svg` (master), `zrinkos-512.png`, `zrinkos.ico` |
| `pjassets/` | Project assets used in this README: `zrinkos-banner.svg` / `.png` |
| `dist/` | Build output (git-ignored) |

## Build the starter store

```bash
python -m pip install -r store/requirements.txt
python store/build.py --check-images
```

This validates every card and writes a deterministic `dist/store.zip` in the v1
CasaOS/ReCasaOS store format (`Apps/<id>/docker-compose.yml` + `category-list.json`).
Pushing to `main` builds the store; a GitHub Release with tag `store-v*` attaches
`store.zip` to the release.

## License

ZrinkOS is licensed under the [Apache License 2.0](LICENSE). The app catalogue in
`store/` is released under the same license. See [NOTICE](NOTICE) for upstream
attributions and the section 4 change notices for the forked repositories.
Container images referenced by the store cards are distributed by their own
projects under their own licenses; the cards only reference them by name.

ZrinkOS is an independent project: it is not affiliated with any other project or
business using a similar name, and is not endorsed by CasaOS, Shanghai IceWhale
Technology Limited or ReCasaOS. All product names and logos are trademarks of their respective
owners; app listings are unofficial and any listing is removed on request.
