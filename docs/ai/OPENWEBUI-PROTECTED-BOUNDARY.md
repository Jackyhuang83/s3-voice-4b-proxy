# P0-2 hard production boundary and exact deletion authorization

Protected production remains untouched by this Git replacement migration:
* Official XiaoZhi A03 (tools/ai/a03-server.sh, Git blob 6e77c603957032b2aa2e0815061c0a61726611e2)
* Protected A04 gateway (tools/ai/a04-edge.sh, de8ce0a8e01bf0ac09036ec21e5efb5e3750a061)
* Existing LLM adapter (tools/ai/a05-config.py, 2b3ac79333369360aa5c514f73d1d64567232816)
* Existing production voice (tools/ai/a06-voice.sh, a9bcd0e39d8a1276fb4f3d8b577cf28e20ff6662)
* deploy/ai/a03 and deploy/ai/a04 directory trees; entire ESP32-S3 / R1 / R2 source and hardware settings, and any other VPS project.
* Current live /opt/s3-voice-webui/private secret and data files, Cloudflare Access/Tunnel routes and old running containers.

Repository deletion means removing **all homegrown browser WebUI voice and search/image code, tools, publishing scripts, workflows, tests, and obsolete docs from the replacement source branch**. It does **not** uninstall, overwrite or modify production until a separately authorized deployment actually runs.

The new upstream Open WebUI container must run on its own Docker Compose project and own named volume, with no published host port, no existing production container mount, and no access to the private old WebUI secret directory. The upstream user account has its own identity; it does not reuse the existing custom WebAuth password or session data. All model keys remain private. No custom WS/Opus/A03 voice bridge is authorized.

Immutable old release commit: fba9f4a77a665842baade41f4c27637223e659ea. This is an emergency Git rollback pointer, not a runtime fallback. On the new source branch, no old homemade WebUI component is allowed to remain active, be vendored back, or be called by any workflow.

Acceptance: retain all protected file Git blobs and all 4B / A03 / A04 files; retire all WebUI files exclusively; no VPS operations or user testing. Preserve upstream Open WebUI branding and license.
