# Vehicle customisation blob

Each garage record (`0x70` bytes, see [layout-crosswalk.md](layout-crosswalk.md)) holds a customisation blob at record `+0x33`, with its length at `+0x04`. This note describes that blob. Both editions use the same format, but each edition's blob can only be read against that edition's own per-vehicle table. Copying a blob from one edition to the other is wrong whenever the vehicle's table differs. That is what crashed SRTT's garage on CRIMINAL and SOLAR (plan Task 10a).

## Where it is read and written

| | SRTT | SRTTR |
|---|---|---|
| Garage record → garage list item (load) | `0xb95990` → `0x5f6760`: copies the blob to item `+0x15` and the length to item `+0x50` unchanged | |
| Garage list item → record (save) | `0xb95870`: copies item `+0x15`/`+0x50` back unchanged | `0x1402a9d70` |
| Vehicle → blob (when a vehicle is stored) | `0x5f6540` → **`0xa97020`** (writer), vehicle state at `vehicle +0xa88` | **`0x1406de550`** |
| Blob → vehicle (on spawn) | `0x5f7d30` → `0xa77870` passes the blob as the spawn's `customization_description`. **`0xa991d0`** reads the header and calls **`0xa98de0`** for the slots. | `0x1406e0630`, `0x1406dddc0` |
| Bit stream | writer `0x880020` (bytes), `0x8800f0` (bits), `0x4d33b0` (one bit); reader `0x880090`, `0x8801d0`, `0x4d3420` | `0x14046df30` (bits) |

The garage list never looks inside the blob. Only spawning a vehicle decodes it. The garage menu spawns each vehicle as the player browses, so a bad blob crashes on browsing, not on load.

## Bit stream

The stream has two cursors. Whole bytes are appended at the byte cursor. Bits fill a separate "bit byte", least significant bit first. When the bit byte is full, or when there is none yet, the next bit claims the byte at the byte cursor as a new bit byte. A field of `n` bits is written as `n // 8` whole bytes, which hold the low-order bits, then `n % 8` bits. So a 10-bit colour is one whole byte and 2 bits that may sit in an earlier byte. The capacity is `0x39` (57) bytes. The stored length is the byte cursor at the end. The writer encodes into the vehicle's previous blob without clearing it (`0x8802c0`), and it sets or clears only the bits it writes. So the unused high bits of the last bit byte can hold residue from an older blob. One fixture vehicle has it (`car_2dr_exoticsports09` in `srtt/saints-row-the-third.rar`, 3 bits). The bytes past the length are zero in the record, because only `length` bytes are copied.

## Fields, in write order

| Field | Width | Meaning |
|---|---|---|
| magic | 4 bytes | `0x0a55b00b` (bytes `0b b0 55 0a`). The reader rejects any other value. |
| sizing | 4 bytes | State bytes `+0x40`, `+0x42`, `+0x41`, `+0x43`, in that order, such as `07 02 07 02`. The reader stores them back as they are. These are probably the front/rear rim and tyre sizes (`vcust_preview_rim_sizing`, `vcust_preview_wheel_sizing`). The converter copies them. |
| levels | 4 × 3 bits | State bytes `+0..+3`. The reader applies each as a level from 0 to 4 (`0xab68d0`). All are 0 in every fixture. |
| colour word | 4 bytes | From and to the vehicle's vtable `+0x64`/`+0x60` (`0xaaba40`/`0xaaba10`). It looks like RGBA, such as `ff800000`. Copied unchanged. |
| variant | 8 bits | Index into the vehicle's cvtf variant list, the same as record `+0x10`. **The reader does not check the range.** |
| flag | 1 bit | State `+0x50` bit 3. |
| per-vehicle slots | see below | One entry per slot of the vehicle's cvtf slot table, in table order. |
| global slots | see below | One entry per slot of `externalized_vehicle_components.xtbl` `<Component_Slots>`, in file order: Rims Front (72 components), Rims Rear (72), Wheels Front (25), Wheels Rear (25) and Grime Value (5). These are identical in both editions. |

Each slot entry is a 1-bit "present" flag. When it is set, the entry continues with the component index, `bit_length(count - 1)` bits wide (0 bits for a one-component slot), then a 1-bit "painted" flag, then, if painted, a 10-bit index into `vehicle_cust_color_pool.xtbl` (694 paints, the same in both editions). A slot with no installed component is a single 0 bit.

The reader stops at the end of the stream, so a missing global entry reads as absent. Every native blob contains all of them.

**Range checks in the SRTT reader (`0xa98de0`).** A per-vehicle component index of at least the slot's count makes the read fail cleanly. A global component index out of range leaves the component pointer NULL, and the reader then dereferences it (`*(NULL + 0xc)`). The variant and paint indices are not checked at all. A blob shifted by even one bit sends later indices out of range, which is how the converted CRIMINAL and SOLAR blobs crash.

## Per-vehicle tables: `<vehicle>.cvtf_pc`

The per-vehicle slot table is not read from `<vehicle>_cust.xtbl` at runtime. It comes from a compiled `<vehicle>.cvtf_pc` (magic `ftvc`, version 2). These files are in `vehicles_preload.vpp_pc` and the `dlcN.vpp_pc` packfiles. SRTT's `patch_compressed.vpp_pc` overrides `car_2dr_standard03`. The cvtf is named after the vehicle (`vehicles.xtbl` `<Name>`). Offsets are relative to the file start plus a base.

| | SRTT (32-bit) | SRTTR (64-bit) |
|---|---|---|
| Base | 8 | 16 |
| Header at base | u32 slot count, slot table offset, −1, 0, variant table offset, variant count, … | the same fields as u64 |
| Slot entry | `0x10` bytes: name offset, camera offset, component array offset, u8 component count, u8 kind | `0x20` bytes: three u64 offsets, u8 count, u8 kind |
| Component | `0x3c` bytes, `+0` u32 name hash | `0x60` bytes, `+0` u32 name hash |
| Variant | `0x30` bytes, `+0` name offset | `0x50` bytes, `+0` name offset |

The slot table holds the XML's `<Component_Slots>` and then its colour slots ("Body Color1", "Window Tint", and so on), each colour slot with one component. Component hashes are the games' lowercase CRC name hash (`tables.name_hash`).

### Where the editions differ

Comparing the cvtf files gives 120 vehicles in both editions, plus two that only SRTT has (`car_2dr_sports09_dlc`, `sp_mdsphere2`). 19 vehicles differ. The slot order is always the same, but slots or components are added or removed:

- `truck_4dr_pickup07` (CRIMINAL): SRTTR adds a variant (`Jimmy`) and a last slot (`Junk/Clutter`). The extra slot entry comes just before the global slots.
- `car_4dr_compact01_yrn` (SOLAR, dlc1) and `car_2dr_standard03`: SRTTR adds an `Exhaust` slot. **The SOLAR that crashed is this vehicle, not `car_4dr_compact01`.** The base Solar's tables are identical in both editions, and its converted blob decodes cleanly in SRTT.
- The others: `bike_exotic01`, `car_2dr_exoticsports09`, `car_4dr_muscle01`, `car_4dr_standard03`, `car_4dr_standard07`, `heli_4dr_police02`, `heli_fighter_01`, `heli_standard_04`, `heli_standard_04_heist`, `sp_ambulance01`, `sp_hearse01` (component order), `sp_ufo02_cs` (a variant name), `suv_4dr_07`, `suv_4dr_07_yrn`, `truck_2dr_cleaner01` and `truck_2dr_flatbed01`.

## Codec and translation (`sr3save/vehcust.py`)

`decode(edition, vehicle, blob)` reads a blob against that edition's table for the vehicle info-slot index. It gives `Field`s in write order. Slots, components and variants are named `(name hash, occurrence)`, because `suv_4dr_luxury06` has two `Combo 1` slots and `car_4dr_muscle01` repeats bumper components. Residue bits become a `residue` field, so `encode` reproduces every native blob exactly. `decode` refuses a wrong magic, an out-of-range index, a blob that ends inside a field or before a global slot, and trailing bytes.

`translate` carries SRTTR fields to SRTT by name. A slot or component that SRTT lacks is dropped, so the slot reads as uninstalled. A variant SRTT lacks becomes SRTT's first variant. Each drop or replacement is reported, and the converter turns it into an `unmapped_id` diagnostic. Residue is dropped. The converter also maps the record's base (`+0x0e`) and look (`+0x10`) variant indices by name.

The tables come from `sr3save/layouts/vehcust.json`, which `tools/build_ids.py` writes from both installs. It holds numbers only: name hashes, component counts and the paint count, with each distinct table stored once.

For the owner's holding set, the converter changes only the 12 CRIMINAL records (the extra SRTTR slot bit is removed; no Junk/Clutter part is fitted) and the 4 dlc1 SOLAR records. Those lose an SRTTR-only exhaust, one `unmapped_id` per slot. Every other blob comes out byte for byte the same.

## Verification

A decoder that follows this note reads every blob in every fixture and capture with its own edition's tables: 3,036 SRTT and 1,920 SRTTR blobs, plus 447 empty ones on non-customisable vehicles. Each read ends at the blob's length with fewer than 8 bits left over, and every index is in range. `tests/test_vehcust.py` checks that decoding and re-encoding gives back every one of them. Run under SRTT's tables, the only blobs that fail are converter output in captures `srtt/12`–`20`: `truck_4dr_pickup07` (bit drift, then out-of-range global indices) and `car_4dr_compact01_yrn` (`Rims Rear` index 101 of 72).
