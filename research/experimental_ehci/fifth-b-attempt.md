# Fifth Experiment B attempt

**Historical result, 6 December 2026. Overall Experiment B is inconclusive.**
One approved matched pair linked and converted. The pair consumed its execution
approval. Independent review passed placement, required production instruction
reachability and module-owned resource assessment. Stock DIPP matched the
pinned release member before and after the experiment.

| Occupied role | Stock bytes | B-005 bytes | B-005 margin within stock occupied pages |
| --- | ---: | ---: | ---: |
| Executable | 16,256 | 16,360 | 24 |
| Writable | 95,484 | 96,640 | 1,664 |

Both images occupy the same executable pages in `[0x13780000, 0x13784000)`
and writable pages in `[0x13785000, 0x1379d000)`. The replacement adds zero
physical or virtual LOAD pages. Its executable span is 128 bytes smaller
than [B-004](fourth-b-attempt.md).

The formal controller object reproduced the development object byte for byte.
In linked `async_status` the back edge at 0x13780ab2 returns to the USBSTS
word load at 0x13780aa0. Each retry checks the fresh fatal and masked status
and samples HW_TIMER on a miss. The stopped path observes ASS clear before
unlink. The running path verifies stale IAA clear and then fresh IAA after
the doorbell. Both reacquire descriptors before reclamation. Uncertain
retirement retains the submitting frames, immediate IPC and DMA backing.
The independent WFS loan clears only on confirmed reply.
[Measured controller integration](https://github.com/lloydsmart/wii-netdisc/blob/cf685e4b796010414e2241c792968ff6e6864fb0/research/experimental_ehci/integration.patch)

Review traced startup, USB discovery, control and bulk, SD, watchdog,
provider dispatch, network worker, NBD, expiry, deferred reply and quarantine.
The dispatcher uses at most 416 of 12,288 module-stack bytes and the worker
368 of 8,192. The reviewed simultaneous module-owned resources suffice for
the supported paths, including retained state on failure. External IOS stack
and kernel object charges, heap fragmentation, scheduling, cache visibility,
caller backing lifetime and blocked-call retirement still require target
evidence. The last Experiment A remains failed at 57/58 under its original
rules. [A timing result](second-attempt.md) · [Resource ledger](third-b-attempt.md#simultaneous-resource-ledger)

## Measurement identities

| Item | Git revision, fingerprint or SHA-256 |
| --- | --- |
| Merged develop / signed implementation | `cf685e4b796010414e2241c792968ff6e6864fb0` / `adef7b13e6c5ec1191443849c4a25989bece15d8` |
| Owner primary fingerprint | `02EBB31CC0032A86C2C0401A1534542E61DC82D3` |
| Preparation | `9cee83f395117f0031fb89db49cd2daef0f259d597c4945e2446c1a567e53112` |
| Executed plan | `c868540f4c7c3f0bb663cce02ea79585fe0abd075ec89f344ee16779281859da` |
| Attempt manifest (1,609 files) | `2594638e56309c694e050c74a648549104acbb8b173c4fb53fb39a19e37c984e` |
| Complete scratch manifest | `7f49d2aa65de3bbca3266c740fd78eeabb244e56cdcc9e70a1588e7c39ea16f4` |
| Qualified image | `e9e16c61ea044ea620807493e57f40d165265fb16845747ba71a06bfaabf0167` |
| Pinned d2x revision | `33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7` |
| Original Wii release ZIP | `c2c7c9c5dad247c48f561a2b08f74359227e09271104dec814dbab4ad97e68d3` |
| Stock DIPP (7,800 bytes) | `2ea1593075912a31a2461c1fef4a1405fd7ae27ad46a052738753dcf1b3e8ca7` |
| Formal and development controller object | `b4569397a9e4b8272a8786a1c271e118f3d637cae22fbfe2b3a460b6efd31333` |
| Ordinary archive | `e92c16ec36c9e62085d0447991defb8ab48b10d46dd9c7e7ad857337cc07ca26` |
| Stock map | `987404066d0705141e3563499669d928ed7c22571cb767a1066093d76eea22e6` |
| Stock original | `a4c77510583d713703867e4a9f81bca7520fe40defa697b6c0c5b24f2e106439` |
| Stock converted | `09bdca8023562aa6a1888b68e204a1204c720d9896a428756a443d939f22c031` |
| Replacement map | `fea1e23c33e46ae5d12127c8f6282ca3d065a7fa1fe2bc1af7cc68b8fd89d530` |
| Replacement original | `707f9b18a229c6d57700cfdd36996f53423c3c5cfa913cb25a6a44645ce7ea69` |
| Replacement converted | `f796502e426a27ecf96c47461029df92a9db676620ba5d4fca48522a36bca39e` |
