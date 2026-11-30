package main

import (
	"fmt"
	"log/slog"

	"github.com/bruno-blauzius/agent-planejador-pulverizacao/services/api/internal/adapter/agentclient"
	"github.com/bruno-blauzius/agent-planejador-pulverizacao/services/api/internal/platform"
	"github.com/bruno-blauzius/agent-planejador-pulverizacao/services/api/internal/usecase"
)

// newPlannerAgent builds the client of the spray-planner agent (ADR 0026), or
// the disabled one when no token is set: the API still starts, and only
// POST /planner/messages answers 502 agent_unavailable.
func newPlannerAgent(cfg platform.PlannerAgentConfig, logger *slog.Logger) (usecase.PlannerAgent, error) {
	if !cfg.Enabled() {
		logger.Warn("planner agent disabled: API_PLANNER_AGENT_TOKEN is not set; POST /planner/messages answers 502 agent_unavailable")
		return agentclient.Disabled{}, nil
	}
	client, err := agentclient.NewClient(agentclient.Config{BaseURL: cfg.BaseURL, Token: cfg.Token, Timeout: cfg.Timeout}, nil)
	if err != nil {
		return nil, fmt.Errorf("building the planner agent client: %w", err)
	}
	return client, nil
}
