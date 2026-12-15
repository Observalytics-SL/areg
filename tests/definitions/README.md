# Definitions used by the tests

`invoice-chaser.json`, `research-summarizer.json` and `outcome-summary.json` are unchanged copies of the examples of ADEF (SC-006) version 3.5.0, from <https://github.com/Observalytics-SL/adef>. The entries in `examples/` point at those files by their `v3.5.0` tag and state their digests. The copies are here so that `tools/test_entries.py` can check those digests without the network.

If an ADEF example changes in a later version, the entries keep pointing at the `v3.5.0` tag and stay correct. To register a newer version of an example, copy the new file here and publish it as a new `agent_version`.
