"""Put the bridge tools on sys.path for the unit tests. No Skyrim, no Unreal."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "unreal" / "SkyBridge"))
