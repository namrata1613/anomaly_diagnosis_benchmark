.PHONY: help install validate validate-strict verify chat-packs run-stub run judge-smoke judge analyse examples report test check clean

help:
	@echo "make install          install dependencies"
	@echo "make validate         validate items/ (the authoring gate)"
	@echo "make validate-strict  as above, warnings also fail"
	@echo "make verify           execution-verify every item that has a _verify dir"
	@echo "make chat-packs       regenerate the standalone packs for chat agents"
	@echo "make run-stub         end-to-end harness run on the stub adapter (runs-dev/)"
	@echo "make run              run the subject matrix (resumable)"
	@echo "make judge-smoke      judge 12 mixed responses -- exercises BOTH rubrics"
	@echo "make judge            judge every raw response (resumable)"
	@echo "make judge-budget     one capped free-tier window, aimed at the gaps"
	@echo "make report           metrics, figures and the four verbatim examples"
	@echo "make test             run the test suite (incl. leak guard)"
	@echo "make check            validate + test. Run this before any commit."

install:
	python3 -m pip install -r requirements.txt

validate:
	python3 scripts/validate_items.py

validate-strict:
	python3 scripts/validate_items.py --strict

verify:
	python3 scripts/verify_item.py --all

chat-packs:
	python3 scripts/make_chat_pack.py

run-stub:
	python3 scripts/run_harness.py --config config/models.stub.yaml --runs runs-dev

run:
	python3 scripts/run_harness.py

judge-smoke:
	python3 scripts/run_judge.py --limit 12 --shuffle

judge:
	python3 scripts/run_judge.py

judge-budget:
	python3 scripts/run_judge.py --model gpt-oss-120b-groq --family warmup_caching --family train_test_leakage --max-calls 25
	python3 scripts/run_judge.py --spread --max-calls 75

judge2:
	python3 scripts/run_judge.py --judge llama33-70b-cf-judge2 --spread --max-calls 40 --only-judged-by gpt-oss-20b-groq-judge --model gpt-oss-120b-groq --model mistral-24b-cf --model qwen3-27b-groq

agreement:
	python3 scripts/agreement.py --a gpt-oss-20b-groq-judge --b llama33-70b-cf-judge2

analyse:
	python3 scripts/analyse.py --judge gpt-oss-20b-groq-judge

examples:
	python3 scripts/extract_examples.py --judge gpt-oss-20b-groq-judge

robustness:
	python3 scripts/robustness.py

report: analyse examples robustness

test:
	python3 -m pytest

check: validate test

clean:
	rm -rf .pytest_cache .verify_scratch
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
