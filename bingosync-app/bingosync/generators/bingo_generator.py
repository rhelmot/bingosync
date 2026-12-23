import json
import logging
import os
import subprocess
import re

from bingosync.settings import GENERATOR_TIMEOUT_SECONDS
from generators_v2.bg2_ccomm_v1 import CCommV1
from generators_v2.bg2_ccomm_v2 import CCommV2
from generators_v2.bg2_sinkout_royale import SinkoutRoyale


logger = logging.getLogger(__name__)

GEN_DIR = os.path.join("generators", "legacy_generator_jsons")
GEN_NAME_TEMPL = "{}_generator.js"

GEN_DIR_V2 = os.path.join("generators", "generator_jsons_v2")

PREFERRED_SIZE_RE = re.compile(r'generator-preferred-size: (\d)+')

# Generator JSONs that use CComm v2 -- only custom for now
CCOMM_V2_FORMATS = ["celeste_v2_custom"]

CCOMM_V2_GAME_LOOKUP = {
    "celeste_v2_sinkout_royale": "celeste_v2_solo_blackout"
}

def load_generator(game_name: str):
    if game_name.startswith("celeste_v2"):
        # first, find the generator json
        json_name = "celeste_v2_lockout" if game_name == "celeste_v2" else game_name
        if game_name in CCOMM_V2_GAME_LOOKUP.keys():
            json_name = CCOMM_V2_GAME_LOOKUP[game_name]
        json_name += ".json"

        board_json : str | None = None
        try:
            filename = os.path.join(GEN_DIR_V2, json_name)
            with open(filename, encoding="utf-8") as json_file:
                board_json = json_file.read()            
        except Exception:
            pass

        if game_name == "celeste_v2_sinkout_royale":
            return SinkoutRoyale(board_json)

        if game_name in CCOMM_V2_FORMATS:
            return CCommV2(board_json)

        # fallback to CCommV1
        return CCommV1(board_json)

    filename = os.path.join(GEN_DIR, GEN_NAME_TEMPL.format(game_name))
    with open(filename) as js_file:
        return BingoGenerator(game_name, js_file.read())


class GeneratorException(Exception):
    pass


class BingoGenerator:
    CACHED_INSTANCES = {}

    @staticmethod
    def loaded(game_name):
        return game_name in BingoGenerator.CACHED_INSTANCES

    @staticmethod
    def instance(game_name):
        if game_name not in BingoGenerator.CACHED_INSTANCES:
            BingoGenerator.CACHED_INSTANCES[game_name] = load_generator(game_name)
        return BingoGenerator.CACHED_INSTANCES[game_name]

    @staticmethod
    def reload(game_name):
        BingoGenerator.CACHED_INSTANCES[game_name] = load_generator(game_name)

    def __init__(self, game_name, generator_js):
        self.game_name = game_name
        self.generator_js_bytes = generator_js.encode("utf-8")

        match = PREFERRED_SIZE_RE.search(generator_js)
        self.preferred_size = int(match.group(1)) if match else 5

    def validate_custom_json(self, custom_json, size=5):
        return []

    def eval(self, js_command):
        js_eval = "\nconsole.log(JSON.stringify(" + js_command + "));"
        full_command = self.generator_js_bytes + js_eval.encode("utf-8")

        try:
            out = subprocess.check_output(["node", "-"], input=full_command, timeout=GENERATOR_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            error_message = "Took too long to generate a bingo board for game '" + self.game_name + "'"
            logging.error(error_message)
            raise GeneratorException(error_message)

        return json.loads(out.decode("utf-8"))

    def get_card(self, seed=None, custom_board=None, size=5):
        if isinstance(size, str) and not size:
            size = self.preferred_size
        size = int(size)

        opts = {"size": size}
        if seed is not None:
            # the generator *actually* treats the seed as a string
            opts["seed"] = str(seed)
        if custom_board is not None:
            opts["custom_board"] = custom_board

        js_command = "bingoGenerator(bingoList, " + json.dumps(opts) + ")"
        card = self.eval(js_command)

        return process_card(card, seed, size)


def process_card(card, seed, size):
    if (isinstance(card, dict)):
        seed = card['seed']
        card = card['objectives']
    
    # the regular SRL generator includes an extra null element at the front, so ignore that
    if len(card) == (size * size) + 1:
        card = card[1:]
    if len(card) != size * size:
        raise Exception("bad card length: " + str(len(card)) + ", card: " + str(card))
    if isinstance(card[0], str):
        # many non-celeste generators just have string lists for generators 
        # and use simple_generator.js, which means the output card will just be list[str]
        x = [{"name": goal or goal, "tier": 0} for goal in card]
    else:
        x = [{"name": goal.get("name", "") or goal, "tier": goal.get("difficulty", "") or 0} for goal in card]
    return seed, x
