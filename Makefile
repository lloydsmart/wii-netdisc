.PHONY: stock-dip-baseline
stock-dip-baseline:
	python3 -B -m scripts.stock_dip_build

.PHONY: experimental-dip-sizing
experimental-dip-sizing:
	python3 -B -m scripts.experimental_dip_build

.PHONY: experimental-adapter-sizing
experimental-adapter-sizing:
	python3 -B -m scripts.experimental_adapter build

.PHONY: experimental-selector-sizing
experimental-selector-sizing:
	python3 -B -m scripts.experimental_selector build

# PC quality gates. Keep the owner-dispatched default target above.
.PHONY: check lint lint-markdown lint-python lint-c lint-shell lint-actions lint-yaml
.PHONY: test test-tcp test-fixture test-dip test-ci test-other hygiene shell-tools

check: hygiene lint test
hygiene:
	python3 -B scripts/check-repository.py
lint: lint-markdown lint-python lint-c lint-shell lint-actions lint-yaml
lint-markdown:
	markdownlint-cli2
lint-actions:
	actionlint -shellcheck shellcheck
lint-python lint-c lint-shell lint-yaml:
	python3 -B scripts/ci_lint.py $(@:lint-%=%)

# Exact Noble packages for standalone scripts. actionlint bundles its own ShellCheck.
shell-tools:
	sudo apt-get update
	sudo apt-get install -y --no-install-recommends shellcheck=0.9.0-1 shfmt=3.8.0-1

.PHONY: test-local-attribution test-rebalance
test-local-attribution:
	timeout 120s python3 -B -m unittest discover -s tests -p test_local_attribution_dip.py -v
test-rebalance:
	timeout 120s python3 -B -m unittest discover -s tests -p test_rebalance_dip.py -v

test: test-ci test-tcp test-fixture test-dip test-other
test-ci:
	python3 -B -m unittest discover -s tests -p 'test_ci*.py' -v
test-tcp:
	timeout 30s python3 -B -m unittest discover -s tests -p test_tcp_peer.py -v
test-fixture:
	timeout 30s python3 -B -m unittest discover -s tests -p test_fixture_sim.py -v
test-dip:
	timeout 300s python3 -B -m unittest discover -s tests -p 'test_*dip.py' -v
test-other:
	@find tests -maxdepth 1 -name 'test_*.py' ! -name 'test_*dip.py' ! -name test_fixture_sim.py \
		! -name test_tcp_peer.py ! -name 'test_ci*.py' -exec sh -ec \
		'for f do timeout 120s python3 -B -m unittest discover -s tests -p "$${f##*/}" -v; done' sh {} +
