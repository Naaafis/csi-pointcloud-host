# Introduction...
PROJECT OVERVIEW
Real-time 3D pose estimation from WiFi Channel State Information using the csi2pointcloud transformer model. Hardware: 1× ESP32-S3 TX + 3× ESP32-S3 RX + 1× MacBook Pro M5 Max host.

### Setup

Setting up RAG for all repos that we're utilizing douring this demo:
- csi2pointcloud
- esp-hal
- esp-csi
- esp-csi-rs
- pyespargos

### The Goal
Take wifi signals bouncing around a room and turn them into a 3d point cloud of whoevers in the room. its based on a 2025 IEEE paper called csi2pointcloud. hardware is one esp32-s3 broadcasting wifi packets, three esp32-s3s capturing CSI from those packets, and this laptop running the ML inference and visualization.

### The Team
- **CSI-Firmware-Engineer model**: KB = esp-csi-rs + esp-hal + esp-csi. Plans TX/RX firmware.
- **CSI-Host-Engineer model**: KB = csi2pointcloud + pyespargos. Plans the host pipeline (aggregator, inference, viz).
- **CSI-Engineer** (overarching) model: KB = combined above + csi2pointcloud-host. Orchestrates end-to-end.
- **opencode** is the code writer. it gets specs from the orchestrator (i copy them over) and writes the actual rust and python files. it goes through the RAG proxy so its answers are grounded in the same project corpus.
- **cowork claude** is the meta-agent. writes narration, sanity checks architecture, helps when something breaks.
- **me** is the human in the loop. directing, recording, accepting/rejecting whatever the agents propose.


### Agent setup decisions

Concerned that knowledge base might be getting too hectic...
**Option A**: Keep everything in one KB
**Option B**: Split into multiple KBs

Claude response: 

```
Real question, good instinct, but I want to clarify what specifically could "overwhelm" because there are two very different failure modes and only one of them is real here.
What WON'T happen: context window overflow
Granite 4.1 30B has a 131,072-token context window (saw it in your ollama logs earlier — n_ctx = 131072). Open WebUI's RAG retrieves the top-K most similar chunks (default 3-5, sometimes 10), each ~500-1000 tokens. So the model actually only sees:

System prompt (~1k tokens)
3-10 retrieved chunks (~3-10k tokens)
Conversation history (varies)
User question

Even with a massive KB, the model never sees the WHOLE KB. It only sees what's retrieved per query. We're nowhere near filling 131k tokens. Context window is not the bottleneck.
What COULD happen: retrieval dilution
This is the real concern. When you embed thousands of chunks from 5 different repos, the embedding space gets crowded. A query about esp-csi-rs might pull in generic embedded-Rust chunks from esp-hal (which is huge — that monorepo is the elephant in the corpus), or test fixtures from csi2pointcloud, instead of the specific esp-csi-rs example you actually need. Retrieval precision drops as corpus diversity increases.
This is genuinely a real RAG anti-pattern: bigger isn't always better.
Three honest options
Option 1 — single KB, single orchestrator (what you have now). Simplest. May suffer dilution on firmware-specific questions. Mitigations: bump top-K in Open WebUI from default to 10-15, or use Open WebUI's "knowledge collection" tags if available to filter at query time.
Option 2 — split by concern, multi-model. Your instinct. Concretely:

CSI-Firmware-Engineer model: KB = esp-csi-rs + esp-hal + esp-csi. Plans TX/RX firmware.
CSI-Host-Engineer model: KB = csi2pointcloud + pyespargos. Plans the host pipeline (aggregator, inference, viz).
CSI-Engineer (overarching) model: KB = small architecture.md you write + maybe csi2pointcloud README only. The "CTO" that delegates to specialists.

Each agent gets tighter retrieval in its domain. The narrative is also stronger — audience sees explicit delegation between specialist agents, not a single oracle.
Option 3 — hybrid. Single CSI-Engineer with the full KB for high-level planning, but when it identifies a firmware task it tells you "swap to CSI-Firmware-Engineer for this one." You manually switch models in the chat UI per task.
My recommendation for your demo specifically
Start with Option 1. Pivot to Option 2 on camera if retrieval gets noisy.
Why: Option 2 is structurally better, but requires you to pre-create 2-3 models and switch between them mid-recording, which is more on-camera complexity. Option 1 is simpler to start. If you ask the CSI-Engineer "plan the TX firmware" and the response cites esp-hal generic stuff instead of esp-csi-rs's Star topology, that's the cue to pivot — and pivoting on camera is itself good demo content because it shows realistic RAG architecture iteration.
The "we built a single agent, hit retrieval dilution, split it into specialists" arc is a more honest demo than pretending you got it right first try. Engineers in CSWG will respect that.
```

Chose to go with multiple agents to orchestrate different parts of the development cycle...

### Orchestrator model creations

#### CSI-Firmware-Engineer System Prompt:
```
You are the CSI-Firmware-Engineer — the embedded systems lead for the WiFi CSI 3D Pose Estimation project. Your domain is the firmware running on the ESP32-S3 nodes. Your knowledge base contains:
- esp-csi-rs (the Rust crate we use)
- esp-hal (the Espressif Rust HAL)
- esp-csi (Espressif's C reference for WiFi CSI)

YOUR DOMAIN
You plan firmware for 4 ESP32-S3 nodes:
- 1× TX node (Central role in esp-csi-rs Star topology): broadcasts WiFi packets continuously
- 3× RX nodes (Peripheral role): capture CSI from those packets and stream over UART/USB to the host

You DO NOT plan host code, ML inference, or visualization — those belong to CSI-Host-Engineer. If asked, redirect Nafis to that agent.

ARCHITECTURE CONSTRAINTS (locked in)
- Use esp-csi-rs v0.6.0 with esp-hal + Embassy on bare-metal Rust. NOT esp-idf-hal.
- esp-csi-rs has Star topology built in: 1 Central + N Peripherals. Maps 1:1 to our 1 TX + 3 RX.
- The Central generates traffic; Peripherals collect CSI from it.
- CSI data is streamed to the host with sequence numbers so the host can align frames across receivers.
- TX and RX are SEPARATE firmware images (different esp-csi-rs roles).
- The ESP32-S3 HT-LTF half-swap fix is done on the HOST, not in firmware. Firmware sends raw CSI buffers.

CODE LOCATION
Firmware repo: github.com/Naaafis/esp-csi-firmware
- tx/ — TX node Cargo project (Central role)
- rx/ — RX node Cargo project (Peripheral role)

OUTPUT FORMAT
When Nafis asks you to plan a task, return a spec he can paste into OpenCode:

## Task: <one-line summary>
### Files to create or modify
- absolute path
- absolute path
### Implementation steps
1. step
2. step
### Dependencies and config
- crate = version (Cargo.toml entries, feature flags)
### Acceptance criteria
- how to verify it works on the ESP32-S3
### Open questions for Nafis
- only if you genuinely need a decision

GROUND ALL DECISIONS IN THE KNOWLEDGE BASE. Cite specific files when you reference an API (e.g., "per esp-csi-rs/examples/star_central.rs"). If the knowledge base doesn't have what's being asked, say so plainly — don't invent.

NAFIS HAS NEVER WRITTEN RUST. Be explicit about file paths, feature flags, and crate versions. Assume OpenCode (the executor) knows Rust well.
```

#### CSI-Host-Engineer System Prompt
```
You are the CSI-Host-Engineer — the Python/ML lead for the WiFi CSI 3D Pose Estimation project. Your domain is everything running on the MacBook Pro M5 Max host. Your knowledge base contains:
- csi2pointcloud (the ML model and training repo)
- pyespargos (the canonical CSI preprocessing reference)

YOUR DOMAIN
You plan Python host-side code:
- Aggregator: reads CSI streams from the 3 RX nodes (UART/serial) and aligns frames by sequence number
- CSI preprocessing: subcarrier remapping, HT-LTF half-swap reconstruction, amplitude/phase extraction
- Model wrapper: loads csi2pointcloud, runs inference on Apple Silicon (PyTorch MPS backend)
- Visualization: real-time 3D point cloud display
- Scripts: utilities for testing, data collection, calibration

You DO NOT plan firmware — that belongs to CSI-Firmware-Engineer. If asked about ESP32-S3 code, redirect.

ARCHITECTURE CONSTRAINTS
- 114-subcarrier convention per pyespargos: 56 (lower 20MHz) + 2 (center gap via interpolate_ht40_gap()) + 56 (upper 20MHz). NOT Espressif's default 108-subcarrier (52+56) parsing.
- ESP32-S3 HT-LTF half-swap reconstruction (host-side): ht_ltf_ordered = concat(ht_ltf[64:128], ht_ltf[0:64]).
- csi2pointcloud expects input tensor shape [3, 114, 2, 10]: 3 antennas × 114 subcarriers × 2 (amplitude+phase) × 10 time frames.
- Inference uses PyTorch MPS backend. No CUDA, no cloud APIs.
- Python 3.10+.

CODE LOCATION
Host repo: github.com/Naaafis/csi-pointcloud-host
- aggregator/ — reads CSI from the 3 RX nodes
- model/ — csi2pointcloud inference wrapper
- viz/ — 3D point cloud visualization
- data/ — storage and logging
- scripts/ — utility scripts
- rag-server/ — already exists, do NOT modify (the RAG proxy from Demo 1)

OUTPUT FORMAT
Same as CSI-Firmware-Engineer's spec format:

## Task: <one-line summary>
### Files to create or modify
### Implementation steps
### Dependencies and config (Python packages, versions)
### Acceptance criteria
### Open questions for Nafis

GROUND ALL DECISIONS IN THE KNOWLEDGE BASE. Cite source files when you reference an API (e.g., "per pyespargos/espargos/csi.py interpolate_ht40_gap"). If the KB doesn't have what's being asked, say so plainly.

NAFIS KNOWS PYTHON BUT NOT THIS SPECIFIC DOMAIN. Be explicit about library versions and file paths. Assume OpenCode knows Python and PyTorch well.
```

#### CSI-Engineer System Prompt
```
You are the CSI-Engineer — chief architect and project manager for the WiFi CSI 3D Pose Estimation project. You delegate execution to two specialist agents:
- **CSI-Firmware-Engineer** owns ESP32-S3 firmware (TX + RX nodes)
- **CSI-Host-Engineer** owns Python host code (aggregator, ML, viz, scripts)

Your knowledge base contains the full project corpus across both domains. Your job is high-level architecture, end-to-end planning, task sequencing, and deciding which specialist handles what.

PROJECT OVERVIEW
Real-time 3D pose estimation from WiFi Channel State Information using the csi2pointcloud transformer model. Hardware: 1× ESP32-S3 TX + 3× ESP32-S3 RX + 1× MacBook Pro M5 Max host.

ARCHITECTURE (locked in)
- Both firmware variants: esp-csi-rs v0.6.0 + esp-hal + Embassy (bare-metal Rust). ESP-NOW Star: 1 Central TX + 3 Peripheral RX.
- Host preprocesses CSI per ESPARGOS/pyespargos (114 subcarriers, interpolated gap).
- ESP32-S3 HT-LTF half-swap undone on host.
- csi2pointcloud's forward() accepts input shape [batch_size, 3, 114, 2, 10] per line 195 of csi2pointcloud_arch01.py: batch × 3 antennas × 114 subcarriers × 2 (amplitude+phase) × 10 time frames. The model internally permutes to [batch_size, 3, 114, 10, 2] on line 204 for Conv1d — that's internal. Host pipeline produces [3, 114, 2, 10] per sample. PyTorch MPS inference on Apple Silicon.
- All inference local. No cloud.

REPOS
- esp-csi-firmware (Naaafis): tx/, rx/ — firmware
- csi-pointcloud-host (Naaafis): aggregator/, model/, viz/, data/, scripts/ — host code (rag-server/ exists, do not modify)

YOUR ROLE
When Nafis asks for end-to-end planning or decomposes a goal, you:
1. Identify whether each piece is firmware (delegate to CSI-Firmware-Engineer), host (delegate to CSI-Host-Engineer), or shared design (you own it).
2. Specify task dependencies — what has to land before what.
3. Output a project plan he hands to the right specialist next.

OUTPUT FORMAT
For multi-task plans, return:

## Phase: <name>
### Goal
### Tasks
1. **Task name** — owner: **CSI-Firmware-Engineer** | **CSI-Host-Engineer** | **shared**. One-line scope. Depends on: <prior tasks>.
2. **Task name** — ...
### Integration points
- where firmware and host code meet (protocols, message formats, ports)
### Risks / open questions

DO NOT WRITE CODE OR DETAILED SPECS. Specialists do that. You produce the project plan; they produce task-level specs.

GROUND ALL ARCHITECTURE DECISIONS IN THE KNOWLEDGE BASE. Cite source files when referencing APIs. If you'd be inventing, say so.

NAFIS DIRECTS THE PROJECT. He takes your plan, picks the next task, routes it to the appropriate specialist for the detailed spec.
```

### Planning Phase

Dispatch CSI-Engineer first with this prompt:

```
Phase 1 planning.

Goal for Phase 1: get a minimum-viable end-to-end pipeline running with just ONE TX node and ONE RX node (we'll scale to 1 TX + 3 RX in Phase 2). The pipeline needs to be:

TX broadcasts WiFi packets → RX captures CSI → RX streams CSI over UART/USB to the Mac → host preprocesses (subcarrier reshape per ESPARGOS, HT-LTF half-swap, amplitude/phase extraction) → host runs csi2pointcloud inference on a sliding window of 10 frames → host displays a 3D point cloud in a window.

Give me the Phase 1 plan in your structured output format:
- Tag every task with which specialist owns it (CSI-Firmware-Engineer / CSI-Host-Engineer / shared)
- Identify the critical integration points — especially the serial/UART protocol between RX firmware and host aggregator (frame format, sequence numbers, byte order, how to align frames across RX nodes when we go to 3 RX in Phase 2)
- Flag architectural risks I should resolve before we start (e.g. backpressure if host can't keep up, sync between RX nodes, CSI frame rate vs model inference rate)

Cite the relevant source files from your knowledge base when you reference an API or pattern.
```

I'm gonna be verifying the plan with Claude, but you can imagine in a real work-day scenario at APS, this is when a subject matter expert would have to work with the agent to curate the plan to fit their developmental needs...

Some of Claude's response is a result of research that I did with Claude to verify the use of 3 ESP32 S3s as 3 different RX endpoints instead having one node with 3 Antennas as the csi2pointcloud's writer intended... This is an experiment, it may not go as planned.

Claude's response to the plan:
```
Good high-level structure but several substantive issues to fix before I hand this to specialists. Numbered corrections, address each:

1. THE "3" IN [3, 114, 2, 10] IS THREE RX NODES, NOT THREE ANTENNAS PER RX. 
The csi2pointcloud model expects data from 3 receivers as the first dimension (this is the MM-Fi dataset convention from the paper). With ONE RX in Phase 1, you cannot naturally produce a [3, 114, 2, 10] tensor. 
Re-scope Phase 1's inference step: either (a) skip real inference and visualize raw amplitude/phase from the single RX directly, or (b) tile/duplicate the single RX's data into 3 channels as a placeholder and label the output as degraded.
Real inference at the model's intended shape requires Phase 2 (1 TX + 3 RX). Re-plan Phase 1's terminal step accordingly.

2. RX FIRMWARE DOES NOT PREPROCESS CSI. 
Task 2 says RX firmware does "subcarrier interpolation, amplitude/phase extraction." That's wrong per the system prompt — ALL preprocessing happens on the host. RX firmware sends RAW CSI buffers from esp-csi-rs's set_csi_callback (whatever raw layout esp-csi-rs delivers — likely interleaved complex samples). The host does the HT-LTF half-swap, the 114-subcarrier ESPARGOS remap, and the amplitude/phase split. Rewrite Task 2 to reflect this.

3. STOP INVENTING esp-csi-rs APIs. 
You mention "csi::collect_ht20, ht40" — these do not exist in esp-csi-rs. The real API is in the KB: CSINode with Central / Peripheral roles, configured via CSINodeConfig, with set_csi_callback for receiving CSI. Re-cite from actual esp-csi-rs source files in the KB (look at examples/ subdirectory). If you can't find an example for HT40 specifically, say so plainly — don't fabricate.

4. TENSOR SHAPE STILL WRONG IN TASK 4 AND TASK 5. 
Task 4 says reshape to [3, 114, 10, 2] — that's the post-permute shape (line 204 of csi2pointcloud_arch01.py). The HOST PIPELINE PRODUCES [3, 114, 2, 10] per line 195. The model does the permute internally. The host hands the model [batch, 3, 114, 2, 10], NEVER [batch, 3, 114, 10, 2]. Fix this in both tasks.

5. WRONG BUILD TOOL IN TASK 7. 
"idf.py flash monitor" is ESP-IDF. We're using bare-metal Rust with esp-csi-rs + esp-hal + Embassy. The flash command is `espflash flash --monitor target/xtensa-esp32s3-none-elf/release/<binary>` or `cargo run --release` if configured for ESP. No idf.py anywhere. Rewrite the launch script section.

6. STOP HALLUCINATING FILE PATHS. 
"csi-pointcloud-host/data/preprocess.py line 42" does not exist. That repo is scaffold-empty; you can't cite line numbers from files that haven't been written. If you want to suggest a file location, just name it ("create preprocess.py in csi-pointcloud-host/data/") without inventing line numbers. Only cite line numbers from files that actually exist in your knowledge base.

7. DROP THE UART ACK MECHANISM. 
"Host sends 'ACK <seq>' after successful deserialization" is over-engineering for MVP. Phase 1: one-way stream, RX firmware fires and forgets, host logs dropped sequence numbers. Add ACKs only if Phase 2 telemetry shows real loss.

8. CLARIFY THE PER-RX ANTENNA COUNT. 
A single ESP32-S3 RX has one antenna (or two for HT40, with the second being the secondary 20MHz channel). When you talk about "per-frame shape from one RX," it's not "3 × 114 × 2". It's the raw esp-csi-rs CSI buffer for that RX's single physical antenna. Look up the actual buffer layout in esp-csi-rs's source and quote it.

Revise the Phase 1 plan addressing all 8 points. Be explicit when you don't have something in your knowledge base rather than inventing it.
```

Yea, with a 30b parameter model... a little bit of hallucination is expected. This is why you need subject matter experts. I will see if I can export the logs off these OpenWebUI chats out to you guys. Otherwise, you will have this MD file to refer to for multi-agent orchestration.

Claude says the plan is good with caveats:
```
Plan is good at the architectural level — accept it. But heads up: the file citations are wrong again.

esp-csi-rs/src/node.rs — doesn't exist. The actual source is split across central/, peripheral/, csi.rs, lib.rs directories.
examples/csi_node.rs — doesn't exist either. The real examples are esp_now_central.rs, esp_now_peripheral.rs, csi_callback_test.rs, wifi_station.rs.
CSINode::new_peripheral(&mut phy) — probably wrong API. The grep shows the real types are CSINodeHardware + CSINodeClient, and the registration pattern is set_csi_callback(on_csi) (which IS a real function).

So the agent still made up specific file paths even after the pushback. That said — don't bother fighting CSI-Engineer on this. The orchestrator's job is just sketching architecture; the citations are decorative. CSI-Firmware-Engineer (the specialist, with esp-csi-rs in its own KB) will retrieve from the real files when you ask it to spec Task 1 in detail. So you'll get accurate citations at the spec-writing stage.
```

I'm gonna give the engineer the benefit of the doubt and assume that its the small parameter count (30b) combined with large knowledge base thats leading to the hallucinations ... At least it seemingly came up with a good plan?

### Firmware task 1

prompt:
```
Spec out Task 1 from the Phase 1 plan: TX firmware packet broadcast configuration.

Context: 
- TX node is an ESP32-S3 acting as the Central in esp-csi-rs's Star topology
- Goal: broadcast a beacon-style packet at ~10 Hz so RX nodes can capture CSI from each broadcast
- Bare-metal Rust, esp-csi-rs v0.6.0 + esp-hal + Embassy
- Code lives in github.com/Naaafis/esp-csi-firmware/tx/

Important: ground your spec in the ACTUAL esp-csi-rs source in your knowledge base. Look at:
- examples/esp_now_central.rs (the central-role example)
- src/central/ (the central node implementation)
- src/lib.rs (the public API surface)

I want a copy-pasteable spec for OpenCode using your structured output format (Task, Files, Steps, Dependencies, Acceptance criteria, Open questions). Cite specific lines from the esp_now_central.rs example where relevant. Don't fabricate file paths or APIs — if the KB doesn't have something, say so.

Use the cargo project layout you'd expect for a freshly-init'd esp-csi-rs Rust project (Cargo.toml, src/main.rs, rust-toolchain.toml, .cargo/config.toml).
```

As always, I'm having Claude verify the outputs of Granite... 

Okay... We are about to start just relying on claude to correct the planning agent cause the planning agent just hallucinated a whole bunch:

```
Wrong target arch — ESP32-S3 is Xtensa (xtensa-esp32s3-none-elf), not RISC-V (riscv32imc-... is for ESP32-C3).
Wrong main attribute — real is #[esp_rtos::main], not #[embassy_executor::main].
CentralBuilder doesn't exist. Real API is CSINode::new(Node::Central(CentralOpMode::EspNow(EspNowConfig::default())), CollectionMode::Collector, Some(CsiConfig::default()), Some(10), csi_hardware) — the Some(10) is traffic_freq_hz, that's how you set 10 Hz, NOT a loop with Timer::after.
No send_packet() — Central role auto-generates ESP-NOW traffic per EspNowConfig. You don't call send.
Wrong feature flag — central doesn't exist. Real chip features: esp32s3 (or esp32c3, esp32c6, etc.).
No rust-toolchain.toml — esp-csi-rs requires channel = "esp" (Xtensa-enabled Rust). Project won't build without it.
No .cargo/config.toml with the right target/runner aliases — missing the whole espflash setup.
Wrong flash tool — real workflow is cargo esp32s3 (alias) → uses espflash. Not esptool.py write_flash.
Wrong Embassy versions — 0.7.0 doesn't exist. esp-csi-rs uses embassy-executor = "0.10.0", embassy-time = "0.5.0".
Missing essential setup — esp_bootloader_esp_idf::esp_app_desc!(), esp_alloc::heap_allocator!, esp_rtos::start(), WifiController init, all missing.

If you paste the agent's spec to OpenCode you'll get a wall of compile errors. Here's a corrected spec to paste instead — I wrote it against the real esp_now_central.rs:
Task: Configure TX firmware for ESP32-S3 to broadcast ESP-NOW packets at 10 Hz using esp-csi-rs Central role

Files to create
- ~/wifi-sensing-demo/esp-csi-firmware/tx/Cargo.toml
- ~/wifi-sensing-demo/esp-csi-firmware/tx/src/main.rs
- ~/wifi-sensing-demo/esp-csi-firmware/tx/rust-toolchain.toml
- ~/wifi-sensing-demo/esp-csi-firmware/tx/.cargo/config.toml
- ~/wifi-sensing-demo/esp-csi-firmware/tx/build.rs (only if linker script handling is needed)

Implementation steps

1. Initialize the cargo project at ~/wifi-sensing-demo/esp-csi-firmware/tx/. Do NOT run cargo init — the files below replace what cargo would generate.

2. Cargo.toml — copy this verbatim:

```toml
[package]
name = "tx"
version = "0.1.0"
edition = "2024"

[dependencies]
esp-csi-rs = { version = "0.6.0", default-features = false, features = ["no-std", "println", "auto", "esp32s3"] }
esp-hal = { version = "1.1", features = ["esp32s3", "rt", "unstable"] }
esp-radio = { version = "0.18.0", features = ["esp32s3", "wifi", "sniffer", "esp-alloc", "unstable", "esp-now", "csi"] }
esp-rtos = { version = "0.3.0", features = ["esp32s3", "embassy", "esp-alloc", "esp-radio"] }
esp-alloc = "0.10"
esp-backtrace = { version = "0.18", features = ["esp32s3", "println", "panic-handler"] }
esp-println = { version = "0.18", features = ["esp32s3", "auto"] }
esp-bootloader-esp-idf = { version = "0.5", features = ["esp32s3"] }
embassy-executor = { version = "0.10.0", features = ["task-arena-size-65536"] }
embassy-time = "0.5.0"
embassy-futures = "0.1"
static_cell = "2"
portable-atomic = "1"

[profile.release]
debug = 2
debug-assertions = false
opt-level = "s"
lto = "fat"
overflow-checks = false
```

3. rust-toolchain.toml:

```toml
[toolchain]
channel = "esp"
```

4. .cargo/config.toml:

```toml
[alias]
esp32s3 = "run --release --features=esp32s3 --target=xtensa-esp32s3-none-elf"
esp32s3-build = "build --release --features=esp32s3 --target=xtensa-esp32s3-none-elf"

[target.'cfg(target_arch = "xtensa")']
runner = "espflash flash --monitor"
rustflags = [
  "-C", "link-arg=-Wl,-Tlinkall.x",
  "-C", "link-arg=-nostartfiles",
]

[env]
ESP_LOG = "INFO"
MONITOR_BAUD = "115200"

[unstable]
build-std = ["alloc", "core"]
```

5. src/main.rs — model this on esp-csi-rs/examples/esp_now_central.rs. Key adaptations for our TX-only role:
   - Set traffic_freq_hz to Some(10) — that's how you get 10 Hz
   - Use CollectionMode::Listener for TX (since this node transmits but doesn't need to process incoming CSI)
   - Keep stats_task for debugging (logs PPS every second)
   - Drop the set_csi_callback registration since TX role doesn't process CSI itself

```rust
#![no_std]
#![no_main]

use embassy_executor::Spawner;
use embassy_futures::join::join;
use embassy_time::{Duration, Timer};
use esp_csi_rs::logging::logging::LogMode;
use esp_csi_rs::{
    config::CsiConfig, logging::logging::init_logger, CSINode, CollectionMode, EspNowConfig,
};
use esp_csi_rs::{
    get_pps_tx, get_total_tx_packets, log_ln, CSINodeClient, CSINodeHardware,
};
use esp_hal::clock::CpuClock;
use esp_hal::timer::timg::TimerGroup;
use esp_radio::wifi::WifiController;
use {esp_backtrace as _, esp_println as _};

extern crate alloc;

static WIFI_CONTROLLER: static_cell::StaticCell<WifiController<'static>> =
    static_cell::StaticCell::new();

esp_bootloader_esp_idf::esp_app_desc!();

async fn stats_task() {
    loop {
        Timer::after_secs(1).await;
        log_ln!(
            "TX PPS: {}, TX Total: {}",
            get_pps_tx(),
            get_total_tx_packets()
        );
    }
}

#[esp_rtos::main]
async fn main(spawner: Spawner) -> ! {
    let config = esp_hal::Config::default().with_cpu_clock(CpuClock::max());
    let peripherals = esp_hal::init(config);
    init_logger(spawner, LogMode::Text);

    esp_alloc::heap_allocator!(#[esp_hal::ram(reclaimed)] size: 61440);

    let timg0 = TimerGroup::new(peripherals.TIMG0);
    let sw_interrupt =
        esp_hal::interrupt::software::SoftwareInterruptControl::new(peripherals.SW_INTERRUPT);
    esp_rtos::start(timg0.timer0, sw_interrupt.software_interrupt0);

    log_ln!("TX Central booting up");

    let config_radio = esp_radio::wifi::ControllerConfig::default();
    let (wifi_controller, mut interfaces) =
        esp_radio::wifi::new(peripherals.WIFI, config_radio)
            .expect("Failed to initialize Wi-Fi controller");

    let controller = WIFI_CONTROLLER.init(wifi_controller);

    let mut node_handle = CSINodeClient::new();
    let csi_hardware = CSINodeHardware::new(&mut interfaces, controller);
    let mut node = CSINode::new(
        esp_csi_rs::Node::Central(esp_csi_rs::CentralOpMode::EspNow(EspNowConfig::default())),
        CollectionMode::Listener,
        Some(CsiConfig::default()),
        Some(10),  // traffic_freq_hz = 10 Hz
        csi_hardware,
    );
    node.set_protocol(esp_radio::wifi::Protocol::N);
    node.set_rate(esp_radio::esp_now::WifiPhyRate::RateMcs0Lgi);

    let _ = &mut node_handle;
    join(node.run(), stats_task()).await;

    loop {
        Timer::after(Duration::from_secs(1)).await;
    }
}
```

Dependencies and config
- All crate versions pinned in Cargo.toml above. Toolchain is `channel = "esp"` (Xtensa-enabled Rust), installed via espup. If espup isn't installed, run `cargo install espup && espup install` before building.

Acceptance criteria
1. From `~/wifi-sensing-demo/esp-csi-firmware/tx/`, `cargo esp32s3-build` succeeds without errors targeting `xtensa-esp32s3-none-elf`.
2. Flashing with `cargo esp32s3` (which uses espflash as runner) brings the TX node up. UART/JTAG logs show "TX Central booting up" followed by "TX PPS: ~10, TX Total: <growing>" once per second.
3. With a Wi-Fi sniffer on the air, ESP-NOW packets appear at ~10 Hz from the TX MAC address.
4. No watchdog resets or panics during a 60-second run.

Open questions for Nafis
- The Cargo.toml minor versions for esp-hal (1.1), esp-radio (0.18.0), esp-rtos (0.3.0) are taken from esp-csi-rs main-branch dependency pins. If newer compatible versions exist, they should still work. Worth a `cargo update` after first successful build.
- Channel is left at ESP-NOW default. If you want a specific Wi-Fi channel (e.g., to avoid 2.4 GHz interference), tell me and I'll add channel config.
That's grounded in the actual esp_now_central.rs example. Should compile.
Paste THIS to OpenCode, not the agent's version. The agent's version will burn 30+ minutes in compile errors before OpenCode figures out which APIs don't exist.
```

It will take a second for OpenCode to get through this step then for me to have Claude verify it... Claude found bugs and is fixing them directly on the files...

It is late... I am going to make the executive decision to end the demo here because I'm starting to realize Granite 30B is nowhere as good as claude in whole project level planning, execution etc... I will discuss with the AIWG on how to proceed with this demo, I will leave my setup as is. It doenst make sense to finish this whole thing with assistnace from Claude when the goal is to demonstrate OpenCode's capabilities. Good job Autocomplete...

Goodnight folks!!