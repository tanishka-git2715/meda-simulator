import random
from meda_repair.instances import make_instance
from meda_repair.faults import inject_fault, build_problem
from meda_repair.repair import repair
from meda_repair.metrics import evaluate

inst = make_instance("random", N=30, n_droplets=10, seed=7)
fault = inject_fault(inst, inst._plan, random.Random(1), "on_path", size=3, n_faults=3)
prob = build_problem(inst, inst._plan, fault, latency=0)
print("fault at t =", fault.t_f, "affected:", sorted(prob.A0))

for m in ["ladder", "global", "naive"]:
    row = evaluate(prob, repair(prob, m))
    print(m, row["success"], row.get("valid"), row.get("replanned"), f'{row["runtime_ms"]:.1f} ms')
