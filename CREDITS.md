# Credits

Snowpeak's code is our own. We learned from, and cross-checked against, these projects:

- **MikuSB** (https://github.com/MikuLeaks/MikuSB, MIT License, Copyright (c) the MikuSB authors).
  An existing server emulator for the same game, used as a read-only reference for protocol opcode names, protobuf
  field numbers and handler semantics. Where logic is ported from it, the file says so. Snowpeak does not
  use MikuSB's launcher, DLL injection or downloaded binaries.
- **CUE4Parse** (https://github.com/FabianFG/CUE4Parse, Apache-2.0) and FModel. The game-specific
  pak format details (index/entry offset XORs, per-pak key derivation, Lua file encryption) are
  documented in CUE4Parse's support for this game. Credit there goes to ByteFun for the Lua decryption.
- **mitmproxy** (https://mitmproxy.org, MIT): local-mode interception, used to answer the game's HTTPS calls locally.
- **Wireshark / Npcap**: traffic capture during research.

MikuSB's MIT license requires its notice to be kept with copies of its code. Any file containing logic ported
from MikuSB carries a reference to it, and this notice applies:

> MIT License. Copyright (c) the MikuSB authors. Permission is hereby granted, free of charge, to any person
> obtaining a copy of this software ... (full text: https://github.com/MikuLeaks/MikuSB/blob/main/LICENSE)
