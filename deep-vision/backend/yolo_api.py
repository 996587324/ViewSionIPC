"""Application composition. API and compute worker run independently."""
from core.runtime import app
from routers import annotation, annotation_workspace, datasets, training, models, inference, streams, operations, edge, edge_plans, visual_debug, vision_agents

for module in (annotation, annotation_workspace, datasets, training, models, inference, streams, operations, edge, edge_plans, visual_debug, vision_agents):
    app.include_router(module.router)
