"""Project witnessed events from the current character's public conversation."""
import re


AGREEMENT = re.compile(r"约定|约好|赴约|约过|承诺|答应|应下|受托|报酬|酬金|定金|押金|许诺|为约|为证|一言为定|说定了|说好了|作数|付清|结清|交货|交付|委托|(?:就|再|会).{0,8}(?:给你|付你|付给)")


def notebook(world, messages, *, include_turn=False):
    scenes = {m["action_id"]: m["text"] for m in messages
              if m.get("role") == "assistant" and m.get("action_id") and isinstance(m.get("text"), str)}
    visits={m["action_id"]:m for m in messages if m.get("role")=="assistant" and m.get("scene_place")
            and m.get("action_id") and not m.get("withheld") and not m.get("scene_relay")}
    for turn, visit in visits.items():
        scene = scenes.get(turn)
        offset = visit.get("scene_offset", 0)
        if scene is not None and type(offset) is int and 0 <= offset <= len(scene):
            scenes[turn] = scene[offset:]
    turn_names = {}
    for name, dossier in world.get("people", {}).items():
        labels = [value for value in [name, *dossier.get("aliases", [])] if isinstance(value, str) and value.strip()]
        for row in dossier.get("history", []):
            turn = row.get("turn")
            if turn in scenes:
                turn_names.setdefault(turn, set()).update(label for label in labels if label in scenes[turn])
    # A secret identity and a public nickname stay separate. Only look for names
    # that have appeared in the current hero's actual scenes.
    patterns = {}
    known_names = set()
    pattern, public_names = None, {}
    for turn in scenes:
        introduced = turn_names.get(turn, set()) - known_names
        if introduced:
            known_names.update(introduced)
            public_names = {name:name for name in known_names}
            short_names = {}
            for name in known_names:
                first, sep, _ = name.partition("·")
                if sep and len(first)>1:
                    short_names.setdefault(first, []).append(name)
            for first, matches in short_names.items():
                public_names.setdefault(first,matches[0] if len(matches)==1 else None)
            pattern=re.compile("|".join(re.escape(n) for n in sorted(public_names,key=lambda n:(-len(n),n))))
        patterns[turn] = pattern, public_names

    def mentions(turn,text):
        pattern, labels = patterns.get(turn,(None,{}))
        return {labels[m[0]] for m in pattern.finditer(text)} if pattern else set()

    scene_people = {turn: mentions(turn,scene) for turn, scene in scenes.items() if turn in turn_names}
    entries = {}
    by_turn = {}

    def add(turn, text, place="", minutes=None):
        key = (turn, text)
        if key not in entries:
            labels = mentions(turn,text)
            nearby = scene_people.get(turn, set())
            if not labels and len(nearby) == 1:
                # The tab collects accounts of a scene, including adjacent
                # dialogue. It does not identify the speaker of a quotation.
                labels = nearby
            visit=visits.get(turn,{})
            moment=visit.get("scene_moment")
            if minutes is None and isinstance(moment,list) and moment and type(moment[0]) in (int,float):
                minutes=moment[0]
            entries[key] = {"text": text, "place": place or visit.get("scene_place",""), "people": sorted(labels-{None}),
                            "agreement": bool(AGREEMENT.search(text)), "minutes": minutes}
            by_turn.setdefault(turn, []).append(entries[key])

    for m in world.get("memories", []):
        if m.get("visible") is not True or m.get("epoch") != world.get("epoch") or m.get("kind") == "secret":
            continue
        turn, text, source = m.get("action"), m.get("text"), m.get("source", "")
        if not isinstance(text, str) or not text.strip():
            continue
        prefix = "本次亲历 · "
        witnessed = isinstance(source, str) and source.startswith(prefix)
        if not turn:
            turn = next((key for key, scene in scenes.items() if text in scene), None)
        if turn in scenes and text not in scenes[turn]:
            continue
        if not witnessed and turn not in scenes:
            continue
        # Older notes can include the DM's reasoning in source and topic.
        place = source[len(prefix):] if witnessed else ""
        add(turn, text, place, m.get("time"))

    # A conversation can introduce a character without a separate public memory.
    # Add just the spoken or narrated paragraph, never a private dossier field.
    for turn, scene in scenes.items():
        labels = turn_names.get(turn, set())
        visit=visits.get(turn)
        if not labels and turn not in by_turn and not visit:
            continue
        known = by_turn.get(turn, [])
        for paragraph in scene.split("\n\n"):
            paragraph = paragraph.strip()
            if not (any(name in paragraph for name in labels) or AGREEMENT.search(paragraph)):
                continue
            if any(paragraph in e["text"] for e in known):continue
            add(turn, paragraph, known[0]["place"] if known else "", known[0]["minutes"] if known else None)

    order = {turn: i for i, turn in enumerate(scenes)}
    result = []
    for turn, text in sorted(entries, key=lambda k: (order.get(k[0], -1), scenes.get(k[0],"").find(k[1]))):
        if not any(text != other["text"] and text in other["text"] for other in by_turn[turn]):
            entry=entries[turn,text]
            result.append({**entry,"turn":turn} if include_turn else entry)
    return result
