# How it works

All of this was read out of the programs of one IHU 3.2, and the numbers were measured in one car. The addresses are for the `DiPO.exe`
with the checksum `4971FD1F`. The code is the reference: [core/carplay.c](../core/carplay.c), [core/video.c](../core/video.c).

## Who does what in the car

| | |
|---|---|
| `DiPO.exe`, with `DipoClient.dll` | talks to the iPhone, always loaded at `0x10000` |
| `DIPOQUEUEMEM` | shared memory with the H.264 stream, "the ring" |
| the car's player | takes the pictures from the ring, with a decoder that is set up for 748 × 480 |
| the menu | tells `DiPO.exe` with one call what is on the screen |

The core replaces none of them. It works on the memory of `DiPO.exe` with `ReadProcessMemory` and `WriteProcessMemory`.

## Before anything is written

`known()` reads the code from `0x1E000` to `0x38000` and makes a checksum of it (FNV-1a over 32-bit words). If it is another one, nothing is
written, and `carplay_link` is `LINK_OTHER`. Then `alone()` takes the name `CarPlayCoreOwner`, so that only one app does all this.

## 1. The larger picture, and 60 a second

At `0xD038C` is a pointer to the client, and from there:

| From the client | What |
|---|---|
| `+0x3C`, then `+0x60` | the settings: width, height, both in millimetres, features, pictures a second |
| `+0x2C`, then `+0x18` | what each further iPhone is told: width, height, both in millimetres |
| `+0x2C`, then `+0x10` | what each further iPhone is told: pictures a second |

The first iPhone after a start of the head unit is told the settings, which are then noted down for all that follow. So both have to be
written, and before the iPhone connects. The core writes 748 × 856 pixels, 134 × 153 mm and 60 pictures a second. The settings also scale
touches, so they always have to fit the iPhone that is connected at the moment.

How many pictures really come is up to the iPhone.

## 2. Getting the picture

The iPhone sends video only while CarPlay is on the screen. The menu says so with a call through shared memory
(`UI_FUNCDB_QUEUE_FUNCTION_nn`, a lock and two events), and `say()` makes the same call. After its answer `DiPO.exe` waits for the first
event once more, **without a limit**. Whoever makes this call has to set that event again, or the car has no CarPlay any more until it restarts.

Before the call, `take()` notes the screen as the phone's already. Then `DiPO.exe` asks the iPhone, but does not ask the menu to switch to
the car's own CarPlay page, which would end the app.

When the menu says something else (camera, call, message), the screen is the car's. The core waits, and asks again afterwards.

## 3. The ring

A record is its length, its data, and zeros up to a multiple of 4. Each picture is two records: 8 bytes of time, then H.264 in which each
unit has its length in front.

The core reads along without taking anything out. But the decoder of the car's player fails with a picture larger than 748 × 480. So `guard()`,
a thread that is more urgent than the player, takes large pictures out before the player sees them. The player then goes on waiting for its
first picture. Pictures in the car's own size are left to it.

## 4. Decoding and drawing

* The decoder is the car's: Renesas OpenMAX IL, `libomxr_core.dll`, component `OMX.RENESAS.VIDEO.DECODER.H264`.
* **Redraw on arrival.** Each decoded picture calls `video_came`. The example passes a queued Qt signal on to the window's thread, one at a time.
  There is no timer in between.
* **Copying.** The decoder's memory is slow to read. `copy_large()` reads 64 bytes with each access. As this may differ between head units,
  the first 60 pictures are copied in both ways in turn, and the faster way is kept.
* **Skipping.** If a newer picture has come out of the decoder already, the older one is not copied at all.
* **Colours** are converted by the graphics chip, from two textures (brightness, and colour in pairs).
* **Anti-aliasing** is off in the example, as it costs a lot of drawing. If no picture was drawn at the last start, it is on again.

The unit's libraries take `float` arguments in other registers than this compiler puts them. So no function that takes a `float` is called.

Measured in the car:

| | |
|---|---|
| 748 × 856, before the faster copy, and with anti-aliasing on | 30 to 53 pictures a second came, about 30 were drawn, the decoder's queue was nearly empty |
| copying 30 pictures at 748 × 480 | 218 ms in the usual way, 135 ms with 64 bytes at a time |
| a touch, from the finger to `DiPO.exe` | 15 ms (median) |

The log has these numbers for every run, in the lines with `[speed]`, `[delay]` and `[video]`.

## 5. Touches

`DiPO.exe` gets all touches itself and keeps the last 60. It passes on those of the finger that it is told, counted from the corner of the
picture's place. So the core

* writes where the picture is (`0xD03AC`, then `+0xC`, and in the touch thread `+0xF0`),
* reads the kept touches, to find the finger that belongs to the press your page was told of, and
* names it with `IPI_DiPO::NotifyTouchEvent` of `IPILib.dll`.

The head unit does not tell the page of every swipe. So a swipe that begins on the picture is passed on without that. A tap that the page did not hear of is never passed on: it may
have been for something of the car's on top of the picture.

The times of the touches are 16 bits long and begin anew every 65.5 seconds. `whole()` takes care of that.

In the tile nothing is passed on, see the open questions.

## Another DiPO.exe

For another version, these have to be found again, and `CODE_SUM` set to its checksum:

* the addresses in the first `enum` of `carplay.c`, and the offsets behind them,
* the numbers of what the menu says (`SAID_...`) and of the screen's owner (`OWNER_...`),
* the form of the ring (`magic`) and of the call's queue (`QUEUE_ROOM`).

**Do not just change the checksum.** With wrong addresses this writes into the memory of a running program of the car.

## Open questions

* **The size after an update.** When the app was updated in the running car, the iPhone stayed at 748 × 480, even after it was connected again
  and although 748 × 856 was in the memory. A restart of the head unit without the iPhone helps: open the app, then connect the iPhone.
* **Drawn pictures.** Why only about 30 a second were drawn, although more were decoded.
* **Touches in the tile.** Passing them on works: the picture's place is then the tile's, moved up by the rows that are not shown. But the head
  unit gets the same swipes and turns the pages of its home screen with them, so both move (tried in a car). A way to keep the swipes from the
  head unit is not known. Taps alone could be passed on, with a button for full view: `screen_hole` leaves a place for one.
* **Another size while connected.** `DipoClient.dll` shows no sign of a way to do it.
