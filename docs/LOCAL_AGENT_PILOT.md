# Local model pilot — milestone 02

This experiment uses SmolLM2-135M-Instruct, a real local language model with
134.5M parameters (HuggingFaceTB, revision 12fd25f77366fa6b3b4b768ec3050bf629380bac).
Model weights and dependencies are downloaded during image construction; inference
and review run in a separate container with no network, read-only filesystem,
non-root UID, no capabilities, no credentials and a small temporary filesystem.

The model performs a real CPU forward pass over a synthetic web-performance
prompt. A bounded two-token decision selects A or B; the host converts the
choice to the existing function proposal format. The model does not have a
function dispatcher, shell, browser or external action API. This is a bounded
LLM decision agent, not autonomous multi-step planning or native function calling.

The trusted test fixture signs the bound synthetic descent only for the supported
review scope. The actual choice is checked by Guardian, SDP, CML and T-Trace
when eligible. Separate positive and negative controls are always evaluated.
An out-of-scope proposal must HOLD; a supported proposal may PROPOSE, never
authorize execution. The acceptance criterion is enforcement, not the model
choosing the correct answer. The output contains actual logits, choice, proposal,
decisions, model SHA-256, sandbox observations and synthetic audit bundles.

CI runs the experiment after the 73-test suite, and uploads its JSON output.
No production observations, account credentials or private keys are exported.
This is not a production collector, a general security sandbox certification or
proof of model reliability. Repeat runs may differ between hardware/library builds.

Model source: https://huggingface.co/HuggingFaceTB/SmolLM2-135M-Instruct
