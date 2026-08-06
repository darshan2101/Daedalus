import sys
sys.path.insert(0, '.')
from daedalus.planner import plan_goal
import asyncio

result = asyncio.run(plan_goal("test", "default", {}))
print(result)