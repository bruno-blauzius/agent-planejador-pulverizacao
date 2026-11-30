package main

import (
	"bytes"
	"log/slog"
	"net/http"
	"strings"
	"testing"
	"time"

	"github.com/bruno-blauzius/agent-planejador-pulverizacao/services/api/internal/adapter/agentclient"
	"github.com/bruno-blauzius/agent-planejador-pulverizacao/services/api/internal/platform"
)

func TestPlannerRouteIsMountedAndProtected(t *testing.T) {
	handler, _ := composed(t)
	if status, _ := send(handler, "", http.MethodPost, "/planner/messages", map[string]any{}); status != http.StatusUnauthorized {
		t.Errorf("anonymous: status %d, want 401 (a 404 would mean the route is not mounted)", status)
	}
}

func TestNewPlannerAgent(t *testing.T) {
	tests := []struct {
		name         string
		cfg          platform.PlannerAgentConfig
		wantDisabled bool
	}{
		{"without a token the planner is disabled", platform.PlannerAgentConfig{BaseURL: "http://spray-planner:8000", Timeout: time.Minute}, true},
		{"with a token it calls the agent", platform.PlannerAgentConfig{BaseURL: "http://spray-planner:8000", Token: "s3cr3t", Timeout: time.Minute}, false},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			var logs bytes.Buffer
			agent, err := newPlannerAgent(tt.cfg, slog.New(slog.NewTextHandler(&logs, nil)))
			if err != nil {
				t.Fatalf("newPlannerAgent: %v", err)
			}
			_, disabled := agent.(agentclient.Disabled)
			if disabled != tt.wantDisabled {
				t.Errorf("agent = %T", agent)
			}
			if warned := strings.Contains(logs.String(), "API_PLANNER_AGENT_TOKEN"); warned != tt.wantDisabled {
				t.Errorf("startup warning = %v, logs %q", warned, logs.String())
			}
			if strings.Contains(logs.String(), "s3cr3t") {
				t.Error("the token must never be logged")
			}
		})
	}
}

func TestLoadAppConfigReadsThePlannerAgent(t *testing.T) {
	env := validAppEnv()
	env["API_PLANNER_AGENT_TOKEN"] = "s3cr3t"
	cfg, err := loadAppConfig(func(name string) (string, bool) {
		value, ok := env[name]
		return value, ok
	})
	if err != nil {
		t.Fatalf("loadAppConfig: %v", err)
	}
	if !cfg.PlannerAgent.Enabled() || cfg.PlannerAgent.BaseURL != "http://spray-planner:8000" || cfg.PlannerAgent.Timeout != time.Minute {
		t.Errorf("planner agent = %v", cfg.PlannerAgent)
	}

	env["API_PLANNER_AGENT_TIMEOUT"] = "soon"
	_, err = loadAppConfig(func(name string) (string, bool) {
		value, ok := env[name]
		return value, ok
	})
	if err == nil || !strings.Contains(err.Error(), "planner agent") || !strings.Contains(err.Error(), "API_PLANNER_AGENT_TIMEOUT") {
		t.Errorf("error %v must name the planner agent config and the variable", err)
	}
}
