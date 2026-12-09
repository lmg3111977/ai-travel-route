# Joint "relevance + spatial compactness" place selection (no timed itinerary)

Scope: picking k≈3–8 of N≈20–50 candidate places in Osaka so they match a free-text prompt AND sit close together, plus a visiting order. No opening hours or time windows. Small data, Claude Haiku-class LLM, cheap per request.

## Q1. Formulations for selecting k of N with relevance minus travel, and which are tractable at N≈20–50, k≈3–8

### Takeaway
The problem is a small orienteering / prize-collecting TSP: maximize the sum of place scores minus λ·route length, or with a distance budget. At N≈20 and k≤7 it can be solved exactly with plain Python enumeration plus a tiny TSP per subset. OR-Tools (drop nodes with penalties) or an ILP (PuLP/Gurobi-style) are only needed if N grows to 50+. ItiNera's "clustering first, then TSP inside clusters" is the proven industrial variant.

### Cited Findings
- **Orienteering problem (OP).** Choose a path from a start node to an end node that visits a subset of nodes, maximizing collected reward under a total cost/time limit. Team OP (TOP) is the same with P paths, each node used at most once. The classic OP can be viewed as a "prize-collecting TSP with a knapsack-type budget." — [Shen et al., OP survey 2025, arXiv 2512.16865](https://arxiv.org/html/2512.16865v1)
- **Classic surveys (older, pre-2017).** Vansteenwegen, Souffriau & Van Oudheusden 2011 compare exact methods and (meta)heuristics. Gunawan, Lau & Vansteenwegen 2016 (EJOR 255(2):315–332) cover variants and the Tourist Trip Design Problem (TTDP) as an application. — [OP survey search summary / RePEc](https://ideas.repec.org/a/eee/ejores/v255y2016i2p315-332.html); [RePEc 2011](https://econpapers.repec.org/RePEc:eee:ejores:v:209:y:2011:i:1:p:1-10)
- **Exact methods scale well past this size.**
  - Kobeaga et al. 2024 branch-and-cut handled OP instances with up to 7,397 nodes.
  - Exact separation for TOP (Bianchessi et al. 2018) is described as practical below about 100 nodes.
  - Hybrid DP with bounding solves many small and medium instances optimally.
  - [OP survey 2025](https://arxiv.org/html/2512.16865v1)
- **LAPPI (Dec 2025): LLM scores, solver selects.**
  - GPT-4 (temperature 0.2) gives each candidate spot a 0–10 compatibility score and a visit duration. Travel times come from Google Maps.
  - Trip planning is then an OP with objective Σ λv·score − λt·(visit + travel time), λv=1.0 and λt=0.1. Subtours are removed by DFJ lazy constraints, solved with Gurobi.
  - [LAPPI arXiv 2512.14138](https://arxiv.org/html/2512.14138v1)
- **OR-Tools has a ready "drop visits" mechanism.**
  - `AddDisjunction([node], penalty)` makes a node optional; the solver pays the penalty when it skips the node. Setting penalty = scaled relevance gives a prize-collecting TSP.
  - Penalty scale matters: too large and every node is visited, too small and good nodes get dropped.
  - [OR-Tools "Penalties and Dropping Visits"](https://developers.google.com/optimization/routing/penalties)
  - A community PCTSP implementation adds a cumulative "Prize" dimension with a minimum-prize bound at the route end. It was not verified against the current API. — [HF route-explainer ortools_pctsp.py](https://huggingface.co/spaces/oookiku/route-explainer/blame/main/models/solvers/ortools/ortools_pctsp.py)
- **ItiNera's Cluster-aware Spatial Optimization (CSO, EMNLP 2024 industry track, deployed service).**
  - It builds a graph with an edge when two POIs are closer than a threshold τ, then finds clusters (the text says community detection; Algorithm 1 repeatedly extracts the largest clique; τ is not reported).
  - Each cluster's score is the sum of its POIs' retrieval scores. Clusters are added in score order until N^c candidates are reached.
  - Cluster order comes from simulated-annealing TSP. Order inside a cluster comes from an exact LP TSP with fixed endpoints.
  - The LLM then picks a subset of the already-ordered list.
  - [ItiNera arXiv 2402.07204v5](https://arxiv.org/html/2402.07204v5)
- **ItiNera found pure integer-programming (orienteering-style) baselines worse on its spatial metrics.** The paper reports pure-IP baselines with "much higher" AM (per-POI gap to TSP-optimal distance) and OL (route overlap) than its cluster approach. Exact numbers were not extracted. — [ItiNera](https://arxiv.org/html/2402.07204v5)

### Inferences
- **Brute force is cheap here (my own arithmetic, not from a source).**
  - Subset counts: C(20,5)=15,504; C(20,7)=77,520; C(30,6)=593,775.
  - Ordering cost per subset: 5!/2 = 60 open-path orderings for k=5, or Held-Karp DP at k≤8.
  - Result: exact search at N=20, k≤6 should finish in well under a second in NumPy. Prune first, for example keep only subsets whose diameter is under X km, or use beam search.
  - The work grows combinatorially past N≈30, k≈7. There, use OR-Tools disjunctions or a PuLP MILP.
- **Practical objective for this product.** max Σ score_i − λ·path_length(order) − μ·(k outside target range), with path_length from a precomputed walking/transit time matrix (haversine × detour factor is free; Google Routes only for the final set). With no time windows, no TOPTW machinery is needed.
- **Clustering first (DBSCAN/HDBSCAN on lat/lng, or "pick the best area then items") is a cheap heuristic.** It closely approximates the OP when places in Osaka group by district (Namba/Umeda/Shinsekai). It also makes results easy to explain ("오늘은 난바 일대").
- **MMR or budgeted max-coverage alone do not model travel.** They need an added distance term. OP/PCTSP models travel directly.

### Gaps
- No source found that benchmarks brute force vs OR-Tools vs ILP at N=20–50 in Python. The timing claims above are my estimate and should be measured.
- ItiNera's τ and N^c values are not reported in the paper.

## Q2. How to produce the per-place relevance score (embeddings, BM25 hybrid, LLM pointwise/listwise, cross-encoder)

### Takeaway
For about 20 candidates, LLM pointwise scoring on a fine ordinal scale (0–10) in one structured-output call is accurate and cheap. 2025 evidence shows it is competitive with listwise ranking at about 1/3.4 of the tokens. A hosted cross-encoder reranker (Voyage rerank-2.5, $0.05 per 1M tokens) is a near-free alternative but gives one relevance number, not per-theme scores.

### Cited Findings
- **"Likert or Not" (2025): pointwise scoring holds up against listwise.**
  - With an 11-point scale, pointwise scoring is "competitive with listwise ranking." Models: Claude 3.5 Sonnet, GPT-4o, Gemini 1.5 Pro, Llama 3.1 405B; 10 BEIR/TREC datasets.
  - Listwise was significantly better in only 9 of 40 model–dataset combinations.
  - Listwise used about 3.4× the input+output tokens. Pointwise is embarrassingly parallel.
  - On TREC-DL19 (GPT-4o), NDCG@10 rose from 0.645 with a 2-point scale to 0.747 with a 7-point scale, equal to listwise (0.747).
  - [arXiv 2505.19334](https://arxiv.org/html/2505.19334v1)
- **Cost comparisons between ranking styles.**
  - RankGPT (listwise, sliding window) roughly doubles pointwise cost. Pairwise all-pairs PRP costs about $7.5 per query vs under $0.15 for pointwise, by that paper's own measurements.
  - Pairwise prompting can cost about 2·k times pointwise (k = window size).
  - [Pointwise ranking paper arXiv 2506.10859](https://arxiv.org/pdf/2506.10859); search summary of [arXiv 2508.16757](https://arxiv.org/pdf/2508.16757)
- **Voyage rerank pricing (official).** rerank-2.5 costs $0.05 per 1M tokens and rerank-2.5-lite $0.02 per 1M. Billed tokens = query tokens × number of documents + all document tokens. — [Voyage pricing](https://docs.voyageai.com/pricing)
- **The LLM-as-scorer pattern is used in hybrid trip planners.** LAPPI uses 0–10 per-spot LLM scores fed to a solver. — [LAPPI](https://arxiv.org/html/2512.14138v1)
- **ItiNera's retrieval stage.** Preference-aware POI retrieval (PPR) uses embeddings after the request is split into sub-requests (Request Decomposition), and cluster scores sum the retrieval scores. — [ItiNera](https://arxiv.org/html/2402.07204v5)

### Inferences
- **Recommended split.**
  - pgvector retrieves about 20 candidates.
  - One Haiku call returns, per alias c01–c20, a score 0–10 for each extracted theme (e.g. 야경/디저트/사진), plus a one-line intro. This is pointwise in output but sees the whole list, so it acts like "listwise context, pointwise labels."
  - Code combines the scores.
  - Per-theme scores feed coverage directly (Q4), which a single cross-encoder score cannot.
- **Cost estimate (my estimate, not sourced).** 20 candidates × about 60 tokens of description is about 1.5–2k input tokens. That is the same order as the current "pick 3–7 + intros" call, so moving selection to code adds almost no LLM cost.
- **BM25 hybrid.** Likely low value with about 150 curated places that have Korean descriptions and tags. Tag/category filters already act as the lexical signal. No direct evidence was found for this domain.

### Gaps
- No benchmark found of Claude Haiku specifically as a pointwise scorer, or for Korean-language POI relevance.
- No evidence found comparing Voyage rerank vs LLM scoring on POI/travel data.

## Q3. Should the LLM pick the final set, or only score while code picks? Evidence on LLM spatial weakness

### Takeaway
Evidence consistently says: let code handle spatial selection and ordering. LLMs produce routes 24–38% longer than optimal (ItinBench). They improve only when given textual cluster hints. Hybrids (ItiNera, LAPPI, TRIP-PAL, Google's trip planner) beat pure-LLM selection on spatial and constraint metrics with little or no loss of relevance.

### Cited Findings
- **ItinBench (Mar 2026, Philadelphia Yelp data, 500 queries).**
  - Models tested: GPT-4o, o1, Gemini 1.5 Pro, Mistral Large, Llama 3.1 8B.
  - With the full dataset, most models' routes were about 24–38% longer than the optimized route. o1 improved to about 9% with an explicit route request and 7.5% with cluster hints.
  - Spatial gains "largely arise when models are given explicit spatial-relation cues," suggesting text manipulation rather than spatial reasoning.
  - Emphasizing spatial optimization reduced o1's verbal (preference) performance.
  - [ItinBench arXiv 2603.19515](https://arxiv.org/html/2603.19515v1)
- **ItiNera vs GPT-4 CoT (pure LLM).**
  - AM (per-POI distance gap to TSP-optimal, meters): Shanghai 86.0 vs 258.3; Hangzhou 30.5 vs 455.0; Beijing 79.2 vs 327.7.
  - Recall is also higher: Shanghai 31.4 vs 18.4.
  - Ablation without CSO (Shanghai): AM 242.8 vs 86.0 and OL 1.04 vs 0.42. Recall rose slightly (32.8 vs 31.4), described as a trade-off between spatial coherence and request match.
  - The LLM only picks a subset of an already-ordered list.
  - [ItiNera](https://arxiv.org/html/2402.07204v5)
- **LAPPI vs GPT-4 few-shot (24 instances).**
  - Total reward 38.83 vs 27.92; POIs visited 4.58 vs 3.13; time deviation 0.55 h vs 1.84 h. Differences are reported significant.
  - The user study had only 12 participants and found no significant difference in satisfaction with spot selection.
  - [LAPPI](https://arxiv.org/html/2512.14138v1)
- **TRIP-PAL (2024).** The LLM converts information into structured data and an automated planner guarantees constraints and optimizes utility. It "outperforms an LLM" across scenarios; the numbers were not extracted (PDF not readable). — [arXiv 2406.10196](https://arxiv.org/abs/2406.10196)
- **Google Research (June 2025).**
  - The LLM proposes the plan (activities plus importance). An optimizer keeps a plan similar to the LLM's while making it feasible: DP per day, then local-search swaps across days.
  - In a San Francisco example it regrouped activities to remove a long cross-city trip.
  - No quantitative metrics were published.
  - [Google Research blog](https://research.google/blog/optimizing-llm-based-trip-planning/)
- **TravelPlanner (2024, older but classic).**
  - GPT-4-Turbo with ReAct reached a 0.6% final pass rate, and no other LLM passed any task.
  - Later hybrid/formal-verification methods report 97% (GPT-4, test set).
  - [TravelPlanner arXiv 2402.01622](https://arxiv.org/pdf/2402.01622); [Formal verification arXiv 2404.11891](https://arxiv.org/pdf/2404.11891)
- **Survey framing.** An EMNLP 2025 paper classifies travel agents into LLM-driven vs hybrid. Hybrids add computational modules such as route optimizers to address LLM limitations. — [TP-RAG, EMNLP 2025](https://aclanthology.org/2025.emnlp-main.626.pdf)

### Inferences
- **The current pipeline (Haiku picks 3–7, then code orders) matches the weaker pattern.** The LLM picks without the distances, so code can only reorder a set that may be spread out. Recommended inversion:
  1. Haiku scores the candidates and writes intros.
  2. Code chooses the set and order by OP.
  3. Optionally, Haiku sees the final set and rewrites the intros to connect them.
- **ItiNera's recall trade-off suggests tuning λ** (travel weight) on a small labeled set. Too high a λ drops the best-matching place.
- **Compromise if the LLM keeps the final pick.** Do it ItiNera-style: give the LLM 2–3 code-built compact candidate sets (or clusters labeled with area names) and let it pick one. ItinBench shows textual cluster hints help LLMs.

### Gaps
- No study found using a Haiku-class (small, cheap) model in such a hybrid. All the evidence uses GPT-4-class models.
- TripCraft was not reviewed (not reached within the search budget).

## Q4. Theme coverage when the user asks for several things (야경 + 디저트 + 사진)

### Takeaway
Model multiple themes as coverage: each extracted theme should be satisfied by at least one chosen place. Use either a hard constraint in the OP/enumeration or a submodular coverage term (e.g. max per theme, or a concave sum), for which greedy selection carries a (1−1/e) guarantee. ItiNera does the analogous step by splitting the request into sub-requests first.

### Cited Findings
- **Coverage as diversity.** Explicit diversification models aspects (query intents, genres) and maximizes their coverage. Utility is typically modular and diversity submodular. — [DUM, arXiv 1411.3650](https://arxiv.org/pdf/1411.3650v1.pdf)
- **Greedy guarantee.** Greedy maximization of a monotone submodular function reaches at least (1−1/e) ≈ 63% of optimal (Nemhauser–Fisher–Wolsey). — [Stanford CS246 slides](https://snap.stanford.edu/class/cs246-2025/WWW/slides/18-submodular.pdf)
- **Most queries have multiple intents**, so results should cover a range of them. For the top-k problem, the (1−1/e) bound is described as the best approximation achievable. — [ICALP 2010 query-intent diversification](https://www.imo.universite-paris-saclay.fr/~kazeykina/files/ICALP10.pdf)
- **ItiNera's Request Decomposition** splits a free-text request into sub-requests before retrieval. — [ItiNera](https://arxiv.org/html/2402.07204v5)

### Inferences
- **Practical recipe.** Haiku extracts themes T1..Tm and gives each candidate a per-theme score s_it.
  - Objective: Σ_t max_{i∈S} s_it (each theme counts its best place once), + α·Σ_i rel_i, − λ·route_len(S).
  - Optionally add a hard constraint that every theme has some s_it ≥ 7.
  - With exhaustive enumeration at N=20, this objective is exact: the submodularity guarantee is only needed for greedy at larger N.
- Max-coverage also stops 4 dessert shops from crowding out the night view, which a plain relevance sum can do.

### Gaps
- No travel-specific paper found that evaluates theme-coverage constraints together with an orienteering route.

## Q5. Keeping variety across repeated requests ("다시 추천") without losing compactness

### Takeaway
No travel-specific study was found. The standard tools are a penalty on previously shown places, MMR-style dissimilarity, and sampling from near-optimal solutions. With exhaustive or OP solving, the cleanest method is to return the next-best compact set under a penalty on places shown before. This keeps compactness because every candidate set is still scored with the travel term.

### Cited Findings
- **MMR (Carbonell & Goldstein, SIGIR 1998)** is the classic diversity-aware re-ranking. Later work defines diversity between routes by spatial distance and notes that diversified top-k routes are NP-hard. — [Spatial diversified top-k routes, JCST 2019](https://www.doi.org/10.1007/s11390-019-1944-6)
- **Geographic diversification for POI recommendation** (Han & Yamana, RecSys 2017) and combined categorical+geographic diversification (2020) exist. — [unpaywall record](https://unpaywall.org/10.1145%2F3428658.3431754)
- **Homogeneity problem.** Independent per-POI scoring can produce homogeneous lists (41 of the top 50 Paris coffee shops were Starbucks). — [CIKM 2020](https://folk.idi.ntnu.no/noervaag/papers/CIKM2020.pdf)
- **Distance-decay intra-list diversity.** A parameter λ controls how much geographically distant pairs count. — [arXiv 2603.06624](https://arxiv.org/pdf/2603.06624)

### Inferences
- **Options for "다시 추천" (my design suggestions, not sourced).**
  - (a) Multiply the scores of places shown earlier in the session by γ<1, or subtract a penalty, then re-solve.
  - (b) Enumerate the top-M sets by objective and pick the best set whose Jaccard overlap with earlier sets is ≤ θ. This ties to the project's existing Jaccard measurement script.
  - (c) Pick a different cluster/area with near-best score ("이번엔 우메다 쪽").
  - (d) Add small random noise to scores (Gumbel/softmax sampling with temperature) so equally good sets rotate.
- Caution: a geographic-MMR "diversity" term spreads places apart, which works against compactness. For repeats, diversify across requests (across sets), not within one set.

### Gaps
- No empirical study found on repeat-request variety vs route compactness trade-offs in travel recommenders.
