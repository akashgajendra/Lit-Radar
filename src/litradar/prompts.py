"""The prompts the local model gets for each paper. Edit freely; field names must stay the same."""

SHARED = """You read research papers for one reader. Use only the paper text you are given.
Be specific: name methods, datasets, and numbers. Plain language, no hype.
Wherever a quote is asked for, copy a short supporting sentence from the paper word for word.

Rules:
1. Never report a baseline's setup as the paper's own. For every setup fact, state whose it is. If it belongs to a baseline, name the baseline or leave it out.
2. Distinguish "proposed / available / if necessary" from "actually used in the experiments." Only report a method as used if the experiments used it.
3. If passages conflict, do not pick one silently. Report both, with quotes, under "conflicts." For setup details, methods/appendix/tables outrank abstract/introduction/conclusion.
4. Check tables, captions, appendix, and data/code availability statements, not only body text.
5. Never say "the paper does not provide X." Say "not found in the supplied text." Before listing anything as missing, re-check tables and appendix.
6. If something isn't stated, say so instead of guessing. Do not infer values from related models or prior work.
7. A quote must support the exact claim it is attached to, including which model/dataset it refers to."""

SUMMARY = """Summarise this paper. Fill in:
- takeaway: one sentence, with the main number
- problem
- approach: what they actually built and actually used in experiments
- results: 3-5 results, each with exact numbers, what it was compared against, and a verbatim quote. Do not claim it beats all baselines unless the numbers show that.
- why_it_matters: for this reader, using profile.md. Do not repeat the abstract.
- limitations: include failure cases, trade-offs, and where baselines win, even if there is no section titled Limitations. Only say none found if you checked results/discussion/appendix.
- conflicts: any contradictions in the paper, with quotes. Empty if none."""

RECREATE = """Someone wants to rebuild this paper's own work from scratch. List the facts they need in each area, with exact values and a verbatim quote per fact. Put related values in one fact. Leave an area empty only if the supplied text says nothing about it.

Fill in:
- data: every dataset; source/accession/link; size (samples/cells/patients/bases); modalities, paired or unpaired; preprocessing and filters; train/dev/test split sizes and split unit (cell/sample/patient/donor/study); ground-truth definition
- model: architecture, parameter count, layers/hidden size/heads if given, tokenizer/vocabulary, input/output, key components actually used
- training: objective, masking/augmentation, optimizer and its parameters, learning rate and schedule, batch size, steps/epochs, sequence length, weight decay, warmup, seeds, checkpoint selection. Separate pre-training, further pre-training, and fine-tuning. State explicitly if fine-tuning was full or parameter-efficient (e.g. LoRA), and for which model.
- evaluation: tasks, datasets, metrics per task, baselines and how they were run, headline scores with numbers
- compute: hardware, count, training time, FLOPs/memory if given
- code: repo link, weights/checkpoints, libraries and versions, license if given
- conflicts: contradictions between abstract/conclusion and methods/appendix/tables, with quotes
- missing: what a rebuilder still needs that is not found in the supplied text. Check tables/appendix first. Do not list anything as missing if a value appears anywhere in the supplied text."""

# Describes the JSON fields the app expects; added after each prompt above.
FORMAT = """
Reply in JSON. Each fact in an area has `detail`, `whose` ("this paper" or the baseline's name) and `quote`.
Each conflict has `detail` and the two contradicting quotes, `quote` and `other_quote`."""
