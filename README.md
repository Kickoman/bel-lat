# bel-lat

Convert cyrillic Belarusian characters to Latin characters using transliteration. Can transliterate in accordance with the ["Instruction on transliteration of geographical names"](https://en.wikipedia.org/wiki/Instruction_on_transliteration_of_Belarusian_geographical_names_with_letters_of_Latin_script) (2000 and 2023) or in accordance with the rules of the [Belarusian Latin alphabet (Łacinka)](https://en.wikipedia.org/wiki/Belarusian_Latin_alphabet).

The Python library and HTTP API also convert between official and classical Belarusian spelling in Cyrillic. The project was originally an npm package (`@skip405/bel-lat`); see [CHANGELOG.md](CHANGELOG.md) for the rewrite notes.

## Library

### Installation

```
pip install -e .
```

### Usage

By default, the library transliterates in accordance with the Łacinka rules.

```python
from bel_lat import translate

translate('Лацінка')  # Łacinka
```

which is equivalent to:

```python
from bel_lat import translate

translate('Лацінка', style='lacinka')  # Łacinka
```

### Instruction for geographical names

You can specify conversion in accordance with the instructions for geographical names (2000 and 2023), e.g.

```python
from bel_lat import translate

translate('Шчучыншчына', style='geo-2000')  # Ščučynščyna
translate('Шчучыншчына', style='geo-2023')  # Shchuchynshchyna
```

All three styles use `ji` for `і` after an apostrophe or a separating soft sign
(`сям'і` → `siamji`). This is a bel-lat extension in the geographical styles.
After `ў`, only `lacinka` uses `ji` (`салаўі` → `sałaŭji`). Custom replacements
for `і` take precedence.

### Cyrillic spelling

Transliteration works on Python 3.10+ without additional dependencies. Install the optional spelling dependencies on Python 3.12+ from a checkout or from a built wheel.

```shell
python -m pip install -e '.[orthography]'
```

```python
from bel_lat import convert_orthography

result = convert_orthography("Снег у Мінску.", to="taraskievica")
assert result.text == "Сьнег у Мінску."
change = result.changes[0]
assert result.text[change.start:change.end] == change.target == "Сьнег"
assert change.source == "Снег"

assert convert_orthography("Мінск", to="taraskievica", proper_names=True).text == "Менск"
assert convert_orthography("плян сыстэмы", to="narkamauka").text == "план сістэмы"
```

Choose the target explicitly. `taraskievica` means classical spelling and `narkamauka` means official spelling. The optional dictionary changes names such as Мінск ↔ Менск and Германія ↔ Нямеччына, including some inflected forms. Ordinary spelling rules apply in both settings. Review the output. Some decisions depend on context and a round trip can lose information.

The engine runs locally. The first spelling request loads bundled rules and dictionaries. A missing dependency, unsupported Python version or unavailable data raises `bel_lat.OrthographyUnavailable`. See [engine maintenance and accuracy](docs/orthography.md).

### Basic replacements

The library allows you to specify your own replacement symbols.

```python
from bel_lat import translate

translate('№', custom_replacements=[('№', ['#'])])  # #
```

**N.B.** if you need more complex conversions please prepare the string beforehand using other means.

### Basic omissions

If you'd like to omit any characters from conversion you can specify `'_omitted'` as a value for a custom replacement.

```python
from bel_lat import translate

translate('абв', custom_replacements=[('б', '_omitted')])  # av
```

**N.B.** conversion is done on a per-character basis, it is not possible to omit multiple characters in a single call.

## API service

A small FastAPI service exposes the same conversion over HTTP.

### Running locally

```
pip install -e ".[service,orthography]"
uvicorn service.main:app --reload
```

### Endpoints

- `POST /translate` — transliterate using one of the three existing styles.
- `POST /orthography` — convert up to 50,000 Unicode code points. Required fields are `text` and `to`. The optional boolean `proper_names` defaults to false. Invalid input returns 422. If the spelling engine is unavailable this route returns 503 and transliteration remains available.
- `GET /changelog?lang=be` — public changes to transliteration and spelling rules. Also supports `ru` and `en`.
- `POST /feedback` — submit a correction or a general note (optional server configuration below).
- `GET /health` — health check.
- `GET /` — basic service info.
- `GET /docs` — interactive Swagger UI (auto-generated).

### Examples

```shell
curl -X POST http://localhost:8000/translate \
  -H 'Content-Type: application/json' \
  -d '{"text": "прывітанне, сусвет"}'
# {"result":"pryvitannie, susviet"}

curl -X POST http://localhost:8000/translate \
  -H 'Content-Type: application/json' \
  -d '{"text": "Шчучыншчына", "style": "geo-2023"}'
# {"result":"Shchuchynshchyna"}

curl -X POST http://localhost:8000/translate \
  -H 'Content-Type: application/json' \
  -d '{"text": "№", "custom_replacements": [["№", ["#"]]]}'
# {"result":"#"}

curl http://localhost:8000/health
# {"status":"ok"}
```

```shell
curl http://127.0.0.1:8000/orthography -H 'Content-Type: application/json' \
  -d '{"text":"снег","to":"taraskievica","proper_names":false}'
# {"result":"сьнег","changes":[{"start":0,"end":5,"from":"снег","to":"сьнег"}]}
```

Each change uses a half-open range `[start, end)` in Unicode code points of `result`. In JavaScript use `Array.from(result)` before slicing. Both conversion routes log the full input and output, including intermediate requests made while typing. The spelling event also records the direction, dictionary setting, engine version, character counts and number of changes.

For a spelling error report, set `style` to the target spelling and include the boolean `proper_names` that was used for the example. Omit this field for transliteration reports.

### Maintaining the public history

For changes affecting transliteration or spelling, prepend an entry to `service/changelog.json` alongside the technical changelog. Supply the date, version, title and explanation in all three languages, plus verified examples. Use `before: null` for a new style. The first example appears on the converter. Technical releases do not need a public entry.

### Optional feedback delivery

Configure `FEEDBACK_BOT_TOKEN` and `FEEDBACK_CHAT_ID` in the server environment, or in a private, untracked Compose `.env`. The chat must already be reachable by the bot. Only enable `FEEDBACK_TRUST_PROXY=1` behind a proxy that overwrites X-Real-IP and when direct access to the application port is restricted. Defaults leave this off. Without credentials, new feedback returns 503. Conversion and history still work.

`POST /feedback` accepts JSON. Generate a fresh UUID v4 for each submission. Reuse it for retries of the same draft. The response is 202 once the message is queued. A repeat within seven days is acknowledged without inserting another message. At most five submissions per IP are accepted in ten minutes (429 with Retry-After).

```json
{"type":"error","submission_id":"ae83f75f-61a7-45f4-9092-bd405d78c9e6","language":"be","style":"lacinka","source":"яе","result":"jaie","expected":"jaje"}
```

For `type: "feedback"` use a required `message` instead of the style and example fields. An error report may include a `comment`. Both kinds accept an optional `contact`. Example fields allow 500 characters each, messages and comments 1500, contact 150.

Compose keeps `FEEDBACK_DB` in the named volume `feedback`. Keep the volume across updates. A background worker sends plain text with link previews disabled, retries failures with backoff and removes delivered messages. Delivery is at least once if Telegram accepts a message but the acknowledgement is lost. Message IDs let recipients recognise a retry. Undelivered messages expire after seven days. The queue retains only a loss count after expiry. Anonymous receipt IDs are kept for seven days, with quota keys cleared after ten minutes. Do not copy the volume into long-lived backups.

Monitor JSON events `feedback_accepted`, `feedback_delivered`, `feedback_failed`, `feedback_expired` and `feedback_queue`. The last is a one-minute snapshot including pending count, oldest age in seconds, number due for deletion within 24 hours (`urgent`), first deletion time (`expires_at`, Unix seconds) and cumulative losses. Alert on the latest `urgent > 0`. Do not log request bodies, bot URLs or contacts.

## Docker

Build and run the API service in a container:

```
docker build -t bel-lat .
docker run --rm -p 8000:8000 bel-lat
```

Then the service is reachable at `http://localhost:8000` as described above.

### Running behind a reverse proxy on a sub-path

If the service isn't served from the domain root (e.g. `example.com/bel-lat` instead of `example.com`), set the `ROOT_PATH` environment variable to that prefix. This tells FastAPI to generate `/docs`, `/redoc` and `/openapi.json` links with the prefix included, so Swagger UI resolves correctly instead of requesting them from the domain root.

```shell
docker run --rm -p 8000:8000 -e ROOT_PATH=/bel-lat bel-lat
```

Matching nginx config. The proxy strips the prefix, the app re-adds it when generating
links — so `ROOT_PATH` and the stripping must always be configured together:

```nginx
# /bel-lat without a trailing slash would not match the block below,
# and would reach the app as /bel-lat -> 404. Redirect it first.
location = /bel-lat {
        return 301 /bel-lat/;
}

location /bel-lat/ {
        # The trailing slash on proxy_pass is what strips the prefix.
        proxy_pass         http://127.0.0.1:8000/;
        proxy_redirect     off;
        proxy_http_version 1.1;
        proxy_set_header   Host $host;
        proxy_set_header   X-Forwarded-Proto $scheme;
}
```

**N.B.** when reading uvicorn's access log, remember it prints `root_path + path`. With
`ROOT_PATH=/bel-lat` a *successful* request to `/` is logged as `GET /bel-lat/ 200`, and a
request that still carries the prefix shows up doubled, as `GET /bel-lat/bel-lat 404`. The
doubling in the log is the symptom of a request that was not stripped, not of a double prefix
being added.

## Testing

```
pip install -e ".[dev,service,orthography]"
pytest
```

## License

bel-lat code is [MIT](LICENSE). The bundled [Pravapis code](src/bel_lat/_pravapis/LICENSE) is MIT © Vladislav Hushcha. Its [data licence index](src/bel_lat/_pravapis/data/LICENSE) identifies the three GrammarDB tables distributed under CC BY-SA 4.0. See [attribution and sources](docs/orthography.md).
