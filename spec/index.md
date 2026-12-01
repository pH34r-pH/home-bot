---
schema_version: 1
document_id: home-bot/overview
role: overview
revision: 1
target_status: mature-complete-product
approval_status: proposed
artifact_acceptance: unspecified
delivery_status: designed-only
delivery_evidence: []
qualifiers: [living-spec-paradigm]
---

# Home Bot

Home Bot is a home inspection robot with a Google Pixel 5 as its brain and sensors, an Arduino Mega for actuator control and a Boe-Bot chassis, developed first in a Webots simulation. Its architecture, operating rules, pilot manual and experiment protocol are described in `README.md`, `AGENTS.md` and `docs/`.

This living specification is onboarded one area at a time. The [robot control core](features/robot-control/index.md) is the first specified area. Every other area, including the hardware profile, the HTTP server, the simulator, the pilot and experiment tools, the operator panel, the Android speech prototype and the firmware, is explicitly unspecified here until it is onboarded; its authority remains its existing documentation and tests.
