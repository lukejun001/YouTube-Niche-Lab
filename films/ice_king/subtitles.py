"""Build English captions from the timed v9 narration."""

from pathlib import Path

HERE = Path(__file__).parent


def timestamp(t):
    seconds, ms = divmod(round(t * 1000), 1000)
    return f"00:{seconds//60:02}:{seconds%60:02},{ms:03}"


def captions(ep, timeline):
    words = [
        (w["w"], w["start"] + item["start"], w["end"] + item["start"])
        for sc, item in zip(ep["scenes"], timeline)
        for w in sc["_words"]
    ]
    index, blocks = 0, []
    for line in (HERE / "captions.txt").read_text(encoding="utf-8-sig").splitlines():
        text = line.replace("|", "\n")
        end = index + len(text.split())
        if text.split() != [w[0] for w in words[index:end]]:
            raise ValueError(f"Caption does not match v9 at word {index}")
        start = words[index][1]
        stop = min(
            words[end - 1][2] + 0.4,
            words[end][1] if end < len(words) else timeline[-1]["start"] + timeline[-1]["dur"],
        )
        if stop <= start or max(map(len, text.splitlines())) > 42:
            raise ValueError(text)
        blocks.append(f"{len(blocks)+1}\n{timestamp(start)} --> {timestamp(stop)}\n{text}\n")
        index = end
    if index != len(words):
        raise ValueError("Missing captions")
    return "\n".join(blocks)
