# Count seedlings from a tray record

Start with [one tray](inputs.json). Its label is text so it can keep the two leading zeros. Each entry in the list represents one seedling. Repeated names count separately.

```json
{"tray":{"label":"007","seedlings":["basil","mint","basil"]}}
```

The outer key `tray` matches the input ID in [the Cycle](cycle.json). Two steps read the label and the list separately. The next step counts the list entries. The last step combines the label and the count into one record. The Cycle checks the list type but does not check individual plant names.

## Try the sample

Run these commands from the repository root. They use the [offline runner](../../../studio/PORTABLE.md) with a temporary workspace and no model calls.

```sh
python3 -B studio/cli.py run --graph examples/portable/trays/cycle.json --input examples/portable/trays/inputs.json --stable --json
```

Look for `"status":"completed"`. The value of `outputs.summary` is `{"count":3,"label":"007"}`.

## Change the list

Use `--input -` to try another record without editing the file. An empty tray has a count of zero.

```sh
printf '%s\n' '{"tray":{"label":"008","seedlings":[]}}' |
  python3 -B studio/cli.py run --graph examples/portable/trays/cycle.json --input - --stable --json
```

## Correct a type error

This example deliberately passes text where the Cycle expects a list. Run it separately. It exits with code 3. The report names `seedlings` in `issues` and leaves `outputs` empty.

```sh
printf '%s\n' '{"tray":{"label":"008","seedlings":"mint"}}' |
  python3 -B studio/cli.py run --graph examples/portable/trays/cycle.json --input - --stable --json
```

Put brackets around the plant name to make a list with one entry. The new run returns `{"count":1,"label":"008"}` in `outputs.summary`.

```sh
printf '%s\n' '{"tray":{"label":"008","seedlings":["mint"]}}' |
  python3 -B studio/cli.py run --graph examples/portable/trays/cycle.json --input - --stable --json
```

If you pass `{"tray":[]}`, the CLI rejects the input before the Cycle starts. Exit code 1 and the message `tray requires object` mean you need to put the list inside a tray record.
