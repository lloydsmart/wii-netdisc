# Who needs the high DIP page on IOS57 v5918?

**R0-03/06, 1 December 2026.** The public records examined identify no owner
with an incompatible requirement for any byte of physical MEM2
`[0x1383f000, 0x13840000)` during DIPP loading or execution on the selected
original-Wii recipe. The closest console report matches the base and release
labels but provides no physical allocations. High-page ownership remains open.
The reviewed static fit places 1,216 bytes of the selector's writable LOAD
on that page. The ownership question covers
all 4,096 bytes, including the padding under provisional page rounding.
[ADR 0013 result](dip-rebalance-sizing-results.md) ·
[Physical extents and stack split](ios57-v5918-dip-runtime-placement.md#a-physical-backing-and-ownership)

## Candidate records and their limits

| Record | Provenance and applicability |
| --- | --- |
| **Source-verified recipe and published base identity** | Upstream tags `33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7` as d2x-v11-beta3. Its Wii 57/5918 recipe specifies 25 contents, including MLOAD, FAT, EHCI, DIPP (ID `0x20`), ES and FFSP. Separately, the libsystitver author publishes SHA-1 `3c5bcf9164a03b36b00841ea32538131bb47ede6` for the official Wii 57/5918 title metadata (TMD). The published method hashes the raw TMD fetched from the update service. This identifies a stock metadata reference. Neither source measures installed custom contents or RAM. [Release][release] · [Selected recipe][recipe] · [Hash table and method][tmd] |
| **Original console report, 5 June 2026** | The owner posted SysCheck ME 2.5.0 output identifying a Wii, Hollywood v0x11 and boot2 v4. The report starts on IOS58 v6176. It lists IOS57 v5918 in slot 57 and labels slot 250 as base 57, d2x-v11beta3. It gives no per-content hashes for slot 250, DIP layout, page translation or event during first DI. The owner later reported that switching to an SSD resolved the launch failure. [Owner's report and follow-up, posts 1 and 3][syscheck] |
| **Derived memory map, adjacent revision** | In booto's published `IPC.cpp` table, the IOS57 version word is `0x0039171f` (v5919). The author describes manually extracting constants. The row gives a PPC-visible MEM2 arena end of `0x935e0000`, below the high page's cached PPC alias `0x9383f000`. An arena boundary cannot identify the IOS owner above it. The table covers a different revision and supplies no installed d2x layout or timed observation. [Fields][fields] · [Extraction provenance][method] · [IOS57 row][row] |
| **Original hardware reload timing** | Bushing instrumented the HackMii Installer on older and newer Wiis during a MINI/boot2-to-IOS transition. On the boot2v4 system the IOS version word changed before PPC–IOS IPC was ready. This distinguishes two observable events. Neither event identifies DIPP loading, first DI return or retirement of ARM, PPC and DMA references. The tested path predates the selected recipe. [Author's timing measurements][timing] |
| **Historical d2x boot and debug reports** | In issue 13 the tester reported a game boot with GX r1141, d2x v8 beta and slot 250/base 57. In issue 34 a tester compared v8 and v9 using a debug WiiFlow build logging to SD around reload. The opening report specifies base 56. These are observations of loader and game outcomes. Neither report identifies a DIP layout, physical range or allocation lifetime. [Issue 13, comments 0–1][boot] · [Issue 34, comments 0 and 18–19][debug] |
| **Different module recipe** | A Fakemote tester reported success with d2x v11-beta1 without identifying the installed manifests. The project's 57/5918 example explicitly adds a seventh module and changes the content count to 26. The discussion gives no address or allocation interval and cannot establish ownership for the six-module control. [Tester's comment][fake-test] · [Versioned recipe example][fake-map] |

## Search boundary and decision

Starting from the [reviewed source map](ios57-v5918-dip-runtime-placement.md#source-map),
the search combined IOS57, v5918 and the d2x release with module inventory,
physical map, reload trace and allocation terms. Address searches included
`1383f000`, its PPC aliases `9383f000` and `d383f000`, and the end
`13840000`. The search also covered upstream DIP linker history, the original
d2x GitHub tracker and all 69 Google Code issue texts, including comments.
The archived text search found no page address or literal `5918`. Issue
attachments and private IRC sessions were outside that text search. The US
Wiimpersonator log linked from the 4.2rev04 index (revision 118407) returned HTTP 404.
[DIP history at the pin][history] · [Original tracker][tracker] · [Archived issue index][archive] · [Update index][update]

A blocker would require another owner to need overlapping physical backing
for an incompatible use while DIP needs the page. A mapping can have aliases,
an access records use at one instant, and an allocation can be idle or movable.
No record examined connects an installed manifest to such a requirement.
Search silence, a clean snapshot or a partial trace cannot establish safe
placement. The low page's effective fetch permissions, alias coherence, live
base-DI stack margin and retirement before reuse also remain open.

**Recommended next decision.** Close this public search unless a concrete
per-instance allocation record or trace surfaces. Commission a documentation-only
assessment of whether a passive observer on the original-layout control could
identify an already-live or transient high-page claim from before DIPP loading
through the return from first DI initialisation. Assess how it would identify
the installed contents, which ARM, PPC and DMA activity it could see, which
idle reservations it could miss, and where its own storage would live.
MLOAD's read path writes during the operation. If no
suitable mechanism can be justified, record that limit and keep placement
unresolved. Even complete coverage of this interval would leave later use and
reload open. R0 remains open and the hardware recovery gate stays closed.
[Observer constraints and recovery boundary](ios57-v5918-dip-runtime-placement.md#conditional-original-layout-observation)

[release]: https://github.com/wiidev/d2x-cios/releases/tag/d2x-v11-beta3
[recipe]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/data/ciosmaps.xml#L250-L302
[tmd]: https://github.com/systemwii/libsystitver/wiki/Official-TMD-Hashes/16d6c47079b5073fbe3127283c0e49fd49b4579f
[syscheck]: https://gbatemp.net/threads/games-do-not-launch-from-any-usb-loaders.682217/#post-10867320
[fields]: https://github.com/dolphin-emu/dolphin/blob/d16ca2e5c877fb2129c38b81a938c5002cf592d8/Source/Core/Core/IOS/IPC.cpp#L91-L112
[method]: https://github.com/dolphin-emu/dolphin/blob/d16ca2e5c877fb2129c38b81a938c5002cf592d8/Source/Core/Core/IOS/IPC.cpp#L142-L157
[row]: https://github.com/dolphin-emu/dolphin/blob/d16ca2e5c877fb2129c38b81a938c5002cf592d8/Source/Core/Core/IOS/IPC.cpp#L326-L332
[timing]: https://hackmii.com/2009/08/timing-is-everything-the-case-of-the-unsoftmoddable-wii/
[boot]: https://storage.googleapis.com/google-code-archive/v2/code.google.com/d2x-cios/issues/issue-13.json
[debug]: https://storage.googleapis.com/google-code-archive/v2/code.google.com/d2x-cios/issues/issue-34.json
[fake-test]: https://github.com/xerpi/fakemote/issues/26#issuecomment-1442798706
[fake-map]: https://github.com/xerpi/fakemote/blob/ad985238dc0716c1f28826eef9b9366689914011/README.md#L21-L39
[history]: https://github.com/wiidev/d2x-cios/commits/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/link.ld
[tracker]: https://github.com/davebaol/d2x-cios/issues
[archive]: https://storage.googleapis.com/google-code-archive/v2/code.google.com/d2x-cios/issues-page-1.json
[update]: https://wiibrew.org/wiki/4.2rev04
