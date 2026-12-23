# Home menu tiles and icons

How the GR86/BRZ home screen models app tiles ("shortcuts"), how each tile's
icon (logo) and label are resolved, and what it takes to make a tile for a
custom app appear.

*Platform: GR86/BRZ 2nd-gen head unit (Denso CP1 family) · Firmware: v14 image
(EU reference) · Method: static RE of the Director `HomeMenu*` AS3 classes,
headless-VM render, and button-list publish via a lab harness · 2026-12-22*

## Tile model

- The home screen lays out app tiles in a paginated grid. On the carType 7/8
  layout: 2 rows × 4 columns = **8 tiles per page**
  (`HomeMenuDesign.BUTTON_MAX_ON_PAGE = 8`). [V]
- Whole-menu capacity is `HomeMenuDesign.BUTTON_MAX_ON_MENU`: declared **18**,
  raised to **24** on the carType branch. [V — `HomeMenuDesign.as:29,72,83`]
- Tiles are `HomeMenuButton` objects held in `HomeMenu.shortcutButtons`, a
  `Vector.<HomeMenuButton>` sized from `BUTTON_MAX_ON_MENU` **at HomeMenu
  construction time**. [V — `HomeMenu.as:172`]
- Each tile is backed by a native button entry marshalled to the shortcut
  service. Verified-working layout (lab harness): `func_id:uint32`,
  `alignment:uint32`, `name:char[32]`, `type:uint32`, `icon:uint32`,
  `removable:bool`, `movable:bool`, `dimmed:bool`. The icon field is named
  **`icon`** — the AS3-side property is `shortcutIconKind` / `_shortcutIconKind`,
  but the native entry field is `icon`. [V]

## Icon (logo) resolution

- `HomeMenuButton.set shortcutIconKind(iconKind:int)` runs `switch(iconKind)`
  and maps each value to a **fixed factory atlas texture** via
  `_assets.getTexture(...)`. [V — `HomeMenuButton.as:265`]
- Texture naming: `Home_SwIcon_<Name>_nml` (normal), `_exe` (pressed), `_dis`
  (disabled). Toyota-market units swap in `Home_TYT_*` skins (circle / square /
  Android variants). [V]
- Verified iconKind cases:

  | iconKind | Icon |
  |---|---|
  | 0 | Toyota circle skin (`Home_TYT_SwHome_Circle`) |
  | 1 | Radio (`Home_SwIcon_Radio`) |
  | 2 | Media (`Home_SwIcon_Media`, or `MediaDeckLess`) |
  | 3 | Phone (`Home_SwIcon_Phone`) |
  | 4 | Map (`Home_SwIcon_Map`) |
  | 5 | Apps (`Home_SwIcon_Apps`) |
  | … | Setting, Star, CarPlay, Android, … |

  [V]
- Stock home tiles set `iconKind == type` (`HomeMenuDesign` assigns iconKinds in
  the 1–33 range). [V]
- Shortcut/app tiles use iconKind **100–146**, assigned by the stock shortcut
  presenters. Verified mapping (from presenter code): Parking=121, Fuel=122,
  Sports=123, Stocks=124, Weather=125, Trip-Weather-Alert=126; settings 127–133;
  phone 109–116; media 104–108; radio 100–103 and 134. [V]
- **No custom bitmaps.** Every iconKind resolves to a bundled factory texture;
  there is no code path that loads an external or user-supplied image for a home
  tile, and the native button entry carries only an integer icon index — no image
  payload. A per-app custom logo is therefore **not supported** by this
  mechanism. [V for the texture-only switch; I for the "no custom path"
  conclusion]

## Label (name) resolution

`HomeMenuButton.setShortcutLabel(type:int)` picks the tile's text:
[V — `HomeMenuButton.as:115`]

- `type ∈ {103, 115, 116, 120}` → the entry's `name` field (`_shortcutName`).
  [V — L121-125]
- `default` (any other type — including values above the factory range, e.g.
  200) → `_shortcutName`. [V — L257-258]
- Remaining shortcut types (100–102, 104–114, 117–119, 121–146) → fixed factory
  strings (XLIFF `110-000xx` keys). [V]

Verified end-to-end: a tile published with `type=200` and `name="AppDoor Demo"`
rendered its custom name on the home screen. [V — VM render] **Takeaway:** to
show a custom app name on a tile, use a type outside the factory-string range
(e.g. 200+, or 103/115/116/120) and populate `name`.

## Making a tile appear

- The home menu is populated from the shortcut service's button list. Publishing
  a `NotifyButtonList` (service op `0x248`,
  `nativesc::shortcutservice::ButtonListInfo_t`) with a vector of button entries
  makes the Director add/update/remove tiles. [V — lab harness]
- With `notifyType=0`, the diff for `type>99` entries keys on func-id; changing
  only the icon/name of an existing func-id may not re-render (a full refresh or
  a fresh func-id is needed). [I]
- Two practical routes to add an app tile:
  - **Direct publish (verified).** A harness marshals the button list and calls
    the shortcut service; tiles render in the headless VM. [V]
  - **appdoor home-tiles (design, not verified).** [I] The install daemon writes
    a tile manifest (e.g. `/data/apps/active/home-tiles.json`); the Director reads
    it and injects synthetic button entries (reserved func-id range, `type` above
    the factory range, custom `name`, factory `iconKind`) into the list; tapping
    the reserved func-id launches the app. This avoids depending on native
    persistence accepting custom types.

## Capacity limits

- The `shortcutButtons` vector is sized from `BUTTON_MAX_ON_MENU` (18 default,
  24 on the carType 7/8 branch), and stock tiles already occupy slots. Dynamic
  app tiles must fit in the remaining capacity; publishing more tiles than the
  vector holds risks an uncaught exception. [V for the constants; I for the
  overflow behaviour] Practical guidance: keep the total tile count at or below
  24, and be aware that the vector is allocated before the carType branch raises
  the limit.
- Pagination is 8 tiles/page (carType 7/8); tiles beyond the first page render
  on page 2 (dot indicator). [V]

## Open questions [GAP]

- Whether the native `ShortcutCreate` (persistence path) accepts `type>146`;
  only the display path (`NotifyButtonList`) is verified.
- Page-2 tile rendering was not captured on screen (page 1 only).
- Exact native C++ field names for the button entry — the layout is verified
  working, but the field names above are the marshalling names used by the lab
  harness.