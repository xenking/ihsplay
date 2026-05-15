# Prompt for ChatGPT Pro review

We are debugging a fork of ihsplay for LG webOS. Goal: Steam Controller 2 (Triton) connected to the TV via SC2 puck should be streamed to a Windows host through Steam Remote Play RemoteHID and behave like native Steam Deck Remote Play.

Please inspect the attached archives:

1. `*-source-logs.tar.gz`
   - docs, current modified source, patches, text logs, verification summaries.
2. `*-dumps.tar.gz`
   - native reference pcaps/usbmon/USBPcap/TSV dumps and failed webOS pcaps.

Main question:
We pivoted from the failed SDL/synthetic topology to a native `steam://hidapi` provider.
Live result is now a functional success: controller works in ihsplay UI and through
RemoteHID in Steam/Big Picture/game paths; host-side Steam controller test through
the proxy passes full functionality. There is still visible latency, pad/touch area
coverage is not fully confirmed, and stream startup can corrupt/black audio/video
for about 30 seconds before recovery.

Current leading hypothesis:
The native `steam://hidapi` path is now the correct base. Remaining problems are
mostly hardening/performance/lifecycle:
- connect-time RemoteHID/control-channel/input flood may starve AV channels;
- webOS media/audio cleanup can leave broken sound until TV reboot;
- raw input forwarding may need startup gating or backpressure;
- pad/touch/battery semantics need explicit validation;
- low-level webOS optimization ideas may be portable from
  `https://github.com/GuiDev1994/moonlight-tv`.

Please compare:
- Native Deck reference `/tmp/sc2-ref-20260515-192744-local`.
- Failed webOS capture `/tmp/sc2-release0300-autostream-local`.
- Successful native provider capture `/tmp/steam-native-provider-m1-local`.
- Direct WinPC USBPcap TSV/zip from `.sc2-win-captures`.
- Modified source under `source-snapshot/` and patches under `repo-status/`.

Questions to answer:
1. Audit the native `steam://hidapi` implementation for correctness and lifecycle bugs.
2. Why can connect-time streaming corrupt/black video/audio for ~30 seconds while input eventually works?
3. Are `stream_overflows=8` and startup input rate around 270 reports/sec likely causing AV/control starvation?
4. Should raw input be delayed, rate-limited, coalesced, or priority-scheduled during session startup?
5. Which audio/NDL/ss4s cleanup bugs can explain TV-wide audio loss until reboot?
6. How should pad/touch-area and battery truth be validated and forwarded?
7. Which exact low-level optimizations from `GuiDev1994/moonlight-tv` are worth porting to ihsplay, and which are risky/noise?
8. What tests should gate the next hardening iteration before PR/MR?

Need practical answer with exact code-level changes and tests to add.
