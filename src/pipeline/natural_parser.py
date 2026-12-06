"""pipeline/natural_parser.py — 自然文の依頼を、パイプラインの引数に読み替える。

「85(ハッコ)が箱化している様子」のような文から、キャラクター・形状・形態・構図を LLM に抜き出させる。
複数の形状に読める言葉（箱化、球体化など）は、下の表の代表の形状に決め打ちする。読み替えた
結果は ``interpretation`` として返し、呼び出し側が利用者に示す（違っていれば形状番号で出し直せる）。
"""

from __future__ import annotations

from typing import Any, Callable

import json

from ..shape.modes import APPENDAGE_CHOICES, LIMB_CHOICES, load_mode_descriptions
from ..shape.objects import MAX_DETAIL, MAX_NAME, PARTS
from ..utils import dataset
from .prompt_builder import LAYOUTS

Ask = Callable[[str, list], dict[str, Any]]

#: 形状を表す言葉 → 代表の形状番号（プロンプトにそのまま載せる）。
SHAPE_WORDS = """\
- 箱・箱化・キューブ・四角くなる → 0
- レンガ・直方体・低い箱 → 1
- 頭はそのままで体だけ箱 → 2
- 膨らむ・膨体・風船のように丸く膨れる → 3
- 球・球体化・ボール・まんまる → 4
- 頭はそのままで体だけ球・2.5 頭身の丸い体 → 5
- 円柱・筒（顔が上の端面にあると明記されているとき） → 6
- 円柱・筒・缶 → 7
- コイン・円盤・メダル → 8
- 床に寝たぺちゃんこ・床に貼り付く → 9
- ぺちゃんこ・平面化・紙のように薄い（人の形のまま） → 10
- 細くなる・細長い平面 → 11
- 横に広がる・幅広の平面 → 12
- 上から押し潰される・プレスされる → 13
- 板・紙・カード・ポスター（四角い一枚になる） → 14
- 反物・布・タオル・巻物 → 15"""


def _instruction(text: str) -> str:
    modes = "\n".join(f"{mode}: {entry['name_ja']}" for mode, entry in sorted(load_mode_descriptions().items()))
    return (
        "次の依頼文から、形状変化イラストの生成に必要な指定を抜き出してください。\n"
        f"[依頼文]\n{text}\n\n"
        f"[形状番号]\n{modes}\n\n"
        "[言葉から形状番号への読み替え]\n形状番号が書かれていればそれを使い、無ければ次の表の代表を選ぶ。\n"
        f"{SHAPE_WORDS}\n\n"
        "[抜き出し方]\n"
        "- subjects: 登場するキャラクターごとに 1 件。character は番号やバッジ（例: 85, 2B, SCG-NNE）があればそれ、"
        "無ければ書かれている名前。バッジに作品コードが付いていれば残す。"
        "mode は形状番号。形状が 1 つしか書かれていなければ全員に同じ番号を入れる。\n"
        "- subjects[].form: そのキャラクターの変形前の形態。コアフォルダ（コアフォルダー・コアフォルダ姿・獣の姿）なら "
        "corefolder、ヒューマノイド（ヒューマノイド姿・人型・人の姿）なら humanoid。依頼文に書かれていなければ null。"
        "「2 人ともコアフォルダ姿」のように全員にかかる書き方なら、全員に同じ値を入れる。\n"
        "- subjects[].object: 形状ではなく、家具・道具・乗り物などの物になる依頼（物品化。例: ソファになる、ベッド化）なら、"
        "その物の名前を入れ、mode は null にする。上の形状の表に当てはまる言葉なら object は null。\n"
        "- subjects[].parts: 物品化で、体の部位が物のどの部分になるかが書かれていれば（例: 肘掛けが腕、背もたれが胴）、"
        f"部位を次のキーで入れる: {', '.join(f'{key}={label}' for key, label in PARTS.items())}。無ければ {{}}。\n"
        "- subjects[].expression: 表情や表情の付け方の指定（例: 困り眉でおちょくりながら甘やかす）。無ければ空文字。\n"
        "- subjects[].tail_layout: 尾をどこから何本出すかの指定（例: 背もたれの左右から 3 本ずつ）。無ければ空文字。\n"
        "- layout: 変化の過程・途中経過・ビフォーアフターを求めていれば sequence、"
        "五面図・設定画・複数方向からの図を求めていれば five-view、それ以外は single。\n"
        "- composition: 変形した姿が場面の物に混ざる・埋もれる・紛れる・挟まる・浮かぶ・載るなど、場面に溶け込む絵を"
        "求めていれば scene、それ以外は showcase。scene のときは、何にどう溶け込むかを scene に書く。\n"
        "- arms / legs: 手足を残す（keep）・しまう（fold）・消す（hide）の指定があれば入れ、無ければ null。\n"
        "- appendages: 耳や尻尾を形に溶け込ませる指定なら integrate、形を保つ指定なら keep、無ければ null。\n"
        "- scene: 場所や背景の指定。無ければ空文字。\n"
        "- extra: 上のどれにも入らない作画の指定。無ければ空文字。\n"
        "次の JSON だけを返してください:\n"
        '{"subjects": [{"character": "85", "mode": 0, "form": null, "object": null, "parts": {}, "expression": "", '
        '"tail_layout": ""}], "layout": "single", "arms": null, "legs": null, '
        '"appendages": null, "composition": "showcase", "scene": "", "extra": ""}'
    )


def _selector(record: dict[str, Any]) -> tuple[str, bool]:
    """引数へ戻すときの指定を ``(値, 名前で指すか)`` で返す。

    ふつうは作品コード付きのバッジ。上流で同じ索引を持つ別 DB のレコード（運命線探偵のカードとその持ち主の
    FLI-D79 など）はバッジで 1 件に決まらないので、作品を添えた名前で指す。どちらでも本人に届かなければ ValueError。
    """
    def same(found: dict[str, Any]) -> bool:
        return all(found.get(key) == record.get(key) for key in ("work_key", "db_key", "id"))

    for token, by_name in ((dataset.full_badge(record), False), (dataset.display_name(record), True)):
        try:
            # 単体は --name、合同は --subjects の id（find_any）で引かれるので、両方で本人に届くことを確かめる
            found = ([dataset.find_character(name=token, work_key=record["work_key"]),
                      dataset.find_any(token, record["work_key"])] if by_name
                     else [dataset.find_character(badge=token)])
        except dataset.CharacterLookupError:
            continue
        if all(same(hit) for hit in found):
            return token, by_name
    raise ValueError(f"{dataset.display_name(record)}（{dataset.full_badge(record)}）を 1 件に決める指定を組み立てられませんでした。"
                     "番号ではなく名前で依頼してください。")


def parse_request(text: str, ask: Ask | None = None, work_key: str | None = None) -> dict[str, Any]:
    """``{"argv": [...], "interpretation": {...}}`` を返す。読み取れなければ ValueError。"""
    if ask is None:
        from ..openai.vision import ask_json as ask
    raw = ask(_instruction(text), [])
    modes = load_mode_descriptions()
    subjects: list[tuple[dict[str, Any], dict[str, Any]]] = []      # (レコード, 合同の --subjects と同じ形の指定)
    for item in raw.get("subjects") or []:
        token, mode = str(item.get("character") or "").strip(), item.get("mode")
        name = " ".join(str(item.get("object") or "").split())[:MAX_NAME]
        if not token or not (name or (isinstance(mode, int) and mode in modes)):
            raise ValueError(f"依頼文からキャラクターと形状を読み取れませんでした: {item}")
        entry: dict[str, Any] = {"object": name} if name else {"mode": mode}
        record = dataset.find_any(token, work_key)
        # 形態は、その子が形態を持つときだけ使う（ほかの作品の子に読み違えた形態を当てない）
        if item.get("form") in dataset.FORMS and item["form"] in ((record.get("ai_hints") or {}).get("forms") or {}):
            entry["form"] = item["form"]
        parts = item.get("parts") if isinstance(item.get("parts"), dict) else {}
        parts = {key: " ".join(str(value).split()) for key, value in parts.items() if key in PARTS and value}
        if parts and name:                       # 部位の割り当ては物品化だけ
            entry["parts"] = parts
        for key in ("expression", "tail_layout"):
            if isinstance(item.get(key), str) and item[key].strip():
                entry[key] = " ".join(item[key].split())[:MAX_DETAIL]
        subjects.append((record, entry))
    if not subjects:
        raise ValueError("依頼文からキャラクターを読み取れませんでした。番号か名前を含めてください。")

    def badge(record: dict[str, Any]) -> str:
        return dataset.full_badge(record)

    first, entry = subjects[0]
    if len(subjects) == 1:
        token, by_name = _selector(first)
        argv = ["--name" if by_name else "--badge", token, "--work", first["work_key"]]
        argv += [f"--object={entry['object']}"] if "object" in entry else ["--mode", str(entry["mode"])]
        argv += ["--form", entry["form"]] if "form" in entry else []
        argv += [f"--part={key}={value}" for key, value in entry.get("parts", {}).items()]
        argv += [f"--{key.replace('_', '-')}={entry[key]}" for key in ("expression", "tail_layout") if key in entry]
    else:
        selectors = [_selector(record) for record, _ in subjects]
        items = [{"id": token, **item} for (token, _), (_, item) in zip(selectors, subjects)]
        argv = [f"--subjects={json.dumps(items, ensure_ascii=False)}"]
        # 名前で指すキャラクターは作品を添えて引く（合同の --subjects は作品を 1 つだけ受け付ける）
        named = {record["work_key"] for (_, by_name), (record, _) in zip(selectors, subjects) if by_name}
        if len(named) > 1:
            raise ValueError("バッジで 1 件に決まらないキャラクターを、別々の作品から合同で指定することはできません。")
        argv += ["--work", *named] if named else []
    layout = raw.get("layout") if raw.get("layout") in LAYOUTS else "single"
    if any("object" in item for _, item in subjects):
        layout = "single"                        # 物品化は 1 枚絵だけ
    if len(subjects) == 1 and layout != "single":
        argv += ["--layout", layout]
    for key, choices in (("arms", LIMB_CHOICES), ("legs", LIMB_CHOICES), ("appendages", APPENDAGE_CHOICES)):
        if raw.get(key) in choices:
            argv += [f"--{key}", raw[key]]
    for key in ("scene", "extra"):
        if isinstance(raw.get(key), str) and raw[key].strip():
            argv.append(f"--{key}={raw[key].strip()}")      # 値が -- で始まっても別の引数として読まれない
    # 場面に溶け込む構図は、1 枚絵で、場面が書かれているときだけ（合同も使える）
    composition = ("scene" if raw.get("composition") == "scene" and layout == "single"
                   and isinstance(raw.get("scene"), str) and raw["scene"].strip() else "showcase")
    if composition == "scene":
        argv.append("--composition=scene")
    return {
        "argv": argv,
        "interpretation": {
            "subjects": [{"character": dataset.display_name(record), "badge": badge(record),
                          "mode": item.get("mode"),
                          **({"form": item["form"]} if "form" in item else {}),
                          "shape": f"物品化「{item['object']}」" if "object" in item else modes[item["mode"]]["name_ja"],
                          **{key: item[key] for key in ("parts", "expression", "tail_layout") if key in item}}
                         for record, item in subjects],
            "layout": layout if len(subjects) == 1 else "single",
            "composition": composition,
            "note": "言葉から形状を読み替えました。違う形状にしたい場合は形状番号を指定してください。",
        },
    }
