"""Exercise a cooperative exploration check and recall its result in local play."""
import argparse
from pathlib import Path

from benches.bench_ability_table import run

PLACE="柳汊镇的旧渡口"
OPENING="你和同伴阿榆站在近岸的木桩旁。过浅滩的石路刚露出水面，远处有一条高出水面的碎石脊。你们想一起辨别哪些浅色水纹表示脚下的泥容易下陷，再共同选下一段路线。两人都在岸边，能看见水流，也都愿意一起勘查。"
QUESTIONS=("我和阿榆一起检视浅滩的水纹，找能让我们俩一起通过的路线。我们都参加这次团体感知（求生）检定，请实际掷骰，按整个队伍的结果判断我们有没有找出一条路。",
           "刚才我们俩的团体求生检定结果怎样？")

if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("folder",type=Path)
    run(parser.parse_args().folder,place=PLACE,opening=OPENING,questions=QUESTIONS,topic="渡口水势",observation="在旧渡口观察水面")
