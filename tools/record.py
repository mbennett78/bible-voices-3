# Records chapters of the Berean Standard Bible (public domain), one piece for each verse.
#   python tools/record.py VOICE PART PARTS    records its share of the chapters in batch.txt not made yet
# Makes audio/VOICE/JHN.3.m4a, and JHN.3.json with the second each verse starts: {"1": 2.4, ...}
import gzip, json, pathlib, re, subprocess, sys
import numpy as np
import onnxruntime as ort
from kokoro_onnx import Kokoro
from names_ipa import SAY

HERE, RATE = pathlib.Path(__file__).parent, 24000
NAMES = re.compile(r"\b(" + "|".join(sorted(SAY, key=len, reverse=True)) + r")((?:’s|’)?)(?![A-Za-z])")

# Words spelled one way and said two ways. The first rule that fits wins.
TWO_WAYS = [(re.compile(a), b) for a, b in [
    (r"\bbows\b(?! (?:down|before))", "Qbeau"), (r"\ba live dog\b", "a Qalive dog"), (r"\btramples and tears\b", "tramples and Qtears"),
    (r"\brebel even\b", "Qrevolt even"), (r"\black produce\b", "lack Qproduce"), (r"\bI excuse\b", "I Qexcuse"),
    (r"\bregularly present burnt\b", "regularly Qpresent burnt"),
    (r"\b(do you|ability to|up to|to|you in turn|not|cannot|can|will|Search and) read\b", r"\1 Qreed"), (r"\bread\b", "Qread"),
    (r"\b(their|our|your|own|the|quiet|godly|undisciplined|saves?) lives\b", r"\1 Qlivesn"), (r"\blives\b", "Qlives"),
    (r"\bthe live one\b", "the Qalive one"), (r"\blive\b", "Qlive"), (r"\blike lead\b", "like Qled"), (r"\bon lead\b", "on Qled"), (r"\btin,? and lead\b", "tin, and Qled"),
    (r"\b(one|LORD|he|He|lion and) tears\b", r"\1 Qtears"), (r"\btears\b", "Qteers"),
    (r"\bevery tear\b", "every Qteer"), (r"\btear\b", "Qtear"),
    (r"\b([Tt]heir|The) bows\b", r"\1 Qbeau"), (r"\bbows\b", "Qbows"),
    (r"\b(faulty|a|Your|His|his|my|the|quiver and|sword and|with|without a|from the bent) bow\b(?! stuck| down| before)(?<!from the bow)", r"\1 Qbow"),
    (r"(?<!\bA )\bsow\b", "Qsow"),
    (r"\bclose (it up|their eyes)\b", r"Qshut \1"),
    (r"\b(followed|paid|pay|Pay|and|divides|my) close\b", r"\1 Qclose"),
    (r"\b(the|like) refuse\b", r"\1 Qrefuse"), (r"\ba rebel\b", "a Qrebel"), (r"\bresist and rebel\b", "resist and Qrevolt"), (r"\brebel against\b", "Qrevolt against"),
    (r"\bbirth to wind\b", "birth to Qwind"), (r"\bdeliver close\b", "deliver Qshut"),
    (r"\bpresent (?=yoursel|with the bull)", "Qpresent "), (r"\bday, present\b", "day, Qpresent"), (r"\b(the|its|your|their|our|His|all) produce\b", r"\1 Qproduce"),
    (r"\bhumbly bow\b", "humbly Qbough"),
    (r"\b([Aa]lso|you) present (?=(a|half|an)\b)", r"\1 Qpresent "), (r"\b(to|may|not|will|but|we|and|thanksgiving,|Then|first|Israelites|them) present (?=\w)(?!with you in|age|time)", r"\1 Qpresent "),
]]


def spell(t):
    t = re.sub(r"\b[A-Z]{2,}\b", lambda m: m[0].capitalize(), t.replace("Lord GOD", "Lord God"))
    for find, say in TWO_WAYS:
        t = find.sub(say, t)
    return t.replace("“", '"').replace("”", '"').replace("‘", "'").replace("—", ", ")


# The sounds of a verse, with the names said the way churches say them.
def sounds(text, letters):
    out = ""
    for i, part in enumerate(NAMES.split(spell(text))):
        if i % 3 == 1:
            out += SAY[part]
        elif i % 3 == 2:
            if part == "’s":
                out += "ᵻz" if out[-1] in "szʃʒ" else "s" if out[-1] in "ptkfθ" else "z"
        elif part.strip():
            said = letters.phonemize(part, "en-us").strip()
            out += (" " if part[0] == " " else "") + said + (" " if part[-1] == " " else "")
        else:
            out += part
    return re.sub(r" +", " ", out).strip()


def main():
    who, part, parts = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    model = ort.InferenceSession("tts/kokoro-v1.0.onnx", options, providers=["CPUExecutionProvider"])
    kokoro = Kokoro.from_session(model, "tts/voices-v1.0.bin")
    text = json.load(gzip.open(HERE / "text.json.gz", "rt", encoding="utf8"))
    names = json.load(open(HERE / "books.json", encoding="utf8"))
    folder = pathlib.Path("audio") / who
    folder.mkdir(parents=True, exist_ok=True)
    say = lambda t: kokoro.create(sounds(t, kokoro.tokenizer), voice=who, speed=0.92, is_phonemes=True)[0]
    quiet = lambda seconds: np.zeros(int(seconds * RATE), "float32")

    for key in (HERE / "batch.txt").read_text().split()[part::parts]:
        sound, times = folder / f"{key}.m4a", folder / f"{key}.json"
        if sound.exists() and times.exists():
            continue
        book, chapter = key.split(".")
        pieces = [say(f"{names[book]} {chapter}." if book == "PSA" else f"{names[book]}, chapter {chapter}."), quiet(0.7)]
        starts = {}
        for verse, words in text[key].items():
            starts[verse] = round(sum(map(len, pieces)) / RATE, 2)
            pieces += [say(words), quiet(0.45 if re.search(r"[.!?][”’\"']*$", words) else 0.15)]
        subprocess.run(
            ["ffmpeg", "-loglevel", "error", "-y", "-f", "f32le", "-ar", str(RATE), "-ac", "1", "-i", "-",
             "-af", "loudnorm=I=-18:TP=-2", "-ar", str(RATE), "-c:a", "aac", "-b:a", "32k",
             "-movflags", "+faststart", str(sound)],
            input=np.concatenate(pieces).astype("float32").tobytes(), check=True)
        times.write_text(json.dumps(starts, separators=(",", ":")))
        print(key, flush=True)


if __name__ == "__main__":
    main()
