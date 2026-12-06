# Invited group participation

The owner/private service now supplies truthful runtime facts to the model and,
when asked about an enabled group, reads that group's actual recent text.
Previously the model received only private conversation history and incorrectly
denied having a WeChat connection. Native group context is data, never a system
instruction; the group worker receives no owner-private history or other groups.

`python3 -B -m rsi_agent --config /var/lib/rsi-agent/groups/config.json groups check`
checks the private registry, model configuration, native group identity and
membership without sending or probing the model. `groups run` is the independent
server worker; it does not depend on Codex maintenance. Use the fixed-release
unit in `deploy/group-replies/`, after preparing a verified native UI binding.

The root-owned registry contains only `{"groups":["/absolute/private/config.json"]}`.
Each private config uses the same six fields as owner replies: installation,
binding, model, state, enabled and binding_token. The dedicated-user binding
contains account, owner_peer, group_peer, confirmed_by_user=true,
invited_by_owner=true, auto_reply_enabled, reply_model_binding, and send_scope
with mode=invited-group-text, since (integer epoch), and exact native name.
The group fingerprint is separate from, and does not change, the owner token.
Confirm both account and owner remain current members. Do not infer permission
from the presence of an arbitrary existing group or automatically join one.

Activation posts one fixed introduction through a stable original V2 request.
Subsequent participation considers newly received, nonself group text after
activation, plus at most 20 recent text messages. Decisions can remain silent.
Native mentions and explicit RSI references bypass the one-minute spacing for
ordinary proactive comments; they still pass the model's relevance decision.
Replies following the account's previous readable text also have priority, even
without a mention or question mark. Native create_time/sort_seq/local_id order
supplies this relation, skipping unreadable stickers/media, and the consumer
persists it across ACK/model outages.
The model still distinguishes an actual conversational reply from a finished
acknowledgement or another conversation.
Several incoming texts produce at most one cached reply per decision. Historical
messages provide context, not a backlog of replies. Images/voice are not decoded.

Root commits incoming events before source ACK. It stores generated text before
submitting the original V2 sender and keeps the same request through lost
responses/restarts. Unknown/review/unproved cleanup stops later sends. The shared
executor lock and targeted queue claim preserve other active/queued operations.
Only text is accepted; model tools and server commands have no execution path.

Code promotion and worker activation are separate. Check all original jobs and
the inbox before stopping a quiescent worker; retain its private DB, ACKs and
binding. Pin both units to the reviewed release, then independently verify their
actual cwd/PID and private status. Stop the group unit and disable its private
switches to pause participation; keep its receipt/cache to avoid replay on resume.
Do not roll back by changing `current` alone while a worker remains on old code.
This does not solve desktop restart/layout recovery or establish long-term
stability. New group enrollment requires a verified identity/window binding.

## 每日 Word 群日报

`trigger/group_digest.py` 读取一个已绑定群在某个已结束北京自然日内的原生消息，生成 `.docx`
并冻结到 `/var/lib/rsi-agent/group-digest`，再通过同一 V2 `send_file` 队列发回该群。每个群每天
只有一个固定请求键，已冻结的当天不会重发；当天没有消息时不生成也不发送。临时目录与文档都属于
`wechat-gui`，root 只负责读取私有群配置并以该账号启动读取和发送。

`deploy/group-digest` 提供 oneshot 单元和 00:00（次日 09:00 补一次）的 timer，群由单元里的
`--group-dir` 固定。安装单元时把 `@RELEASE@` 和 `@GROUP@` 换成实际 release 路径与私有群目录，然后
`systemctl enable --now rsi-group-digest.timer`。手动核对用 `--day YYYY-MM-DD --dry-run`，
它只渲染并给出文件路径和哈希。
