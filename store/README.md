# RectangleOS starter store

Compose cards for the apps RectangleOS ships by default. The layout is the v1
CasaOS / ReCasaOS store format, so the built zip can be added to a box with
"Add a store by URL" (App Store → More apps → paste the URL).

## Adding an app

1. Create `Apps/<id>/docker-compose.yml`; the folder name must match the
   top-level `name` of the compose file.
2. The compose file needs a `services` block where every service has an
   `image`, and an `x-casaos` block with at least `architectures`, `main`,
   `title.en_US`, `icon`, `category`, `port_map` and `scheme`.
3. `category` must exist in `category-list.json`.
4. Hotlink the icon from the project's own repository or website; never copy
   third-party logos into this repository.
5. Build and validate:

```bash
python -m pip install -r store/requirements.txt
python store/build.py                 # validate + write dist/store.zip
python store/build.py --check-images  # also HEAD every image on its registry
```

## Output

`dist/store.zip` contains:

```
Apps/<id>/docker-compose.yml
category-list.json
recommend-list.json
README.md
```

The zip is deterministic: fixed file order, timestamps and metadata, LF line
endings. Same sources, same bytes.

## License

Apache-2.0. App names and logos are trademarks of their respective owners;
listings are unofficial and removed on request.
