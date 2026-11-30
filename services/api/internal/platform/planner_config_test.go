package platform_test

import (
	"fmt"
	"strings"
	"testing"
	"time"

	"github.com/bruno-blauzius/agent-planejador-pulverizacao/services/api/internal/platform"
)

func TestLoadPlannerAgentConfig(t *testing.T) {
	tests := []struct {
		name string
		env  map[string]string
		want platform.PlannerAgentConfig
	}{
		{"defaults: disabled without a token", nil,
			platform.PlannerAgentConfig{BaseURL: "http://spray-planner:8000", Timeout: time.Minute}},
		{"overrides", map[string]string{
			"API_PLANNER_AGENT_URL": "http://localhost:8001/", "API_PLANNER_AGENT_TOKEN": " t0ken ", "API_PLANNER_AGENT_TIMEOUT": "90s",
		}, platform.PlannerAgentConfig{BaseURL: "http://localhost:8001", Token: "t0ken", Timeout: 90 * time.Second}},
		{"https internal host", map[string]string{"API_PLANNER_AGENT_URL": "https://spray-planner.internal"},
			platform.PlannerAgentConfig{BaseURL: "https://spray-planner.internal", Timeout: time.Minute}},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			cfg, err := platform.LoadPlannerAgentConfig(fakeEnv(tt.env))
			if err != nil {
				t.Fatalf("LoadPlannerAgentConfig: %v", err)
			}
			if cfg != tt.want {
				t.Errorf("cfg = %+v, want %+v", cfg, tt.want)
			}
			if cfg.Enabled() != (tt.want.Token != "") {
				t.Errorf("Enabled = %v", cfg.Enabled())
			}
		})
	}
}

func TestLoadPlannerAgentConfigRejects(t *testing.T) {
	tests := []struct{ name, variable, value string }{
		{"not a url", "API_PLANNER_AGENT_URL", "spray-planner:8000"},
		{"ftp", "API_PLANNER_AGENT_URL", "ftp://spray-planner"},
		{"credentials in the url", "API_PLANNER_AGENT_URL", "http://user:pass@spray-planner:8000"},
		{"query", "API_PLANNER_AGENT_URL", "http://spray-planner:8000?x=1"},
		{"timeout not a duration", "API_PLANNER_AGENT_TIMEOUT", "60"},
		{"zero timeout", "API_PLANNER_AGENT_TIMEOUT", "0s"},
		{"timeout too long", "API_PLANNER_AGENT_TIMEOUT", "10m"},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			_, err := platform.LoadPlannerAgentConfig(fakeEnv(map[string]string{tt.variable: tt.value}))
			if err == nil || !strings.Contains(err.Error(), tt.variable) {
				t.Errorf("error %v must name %s", err, tt.variable)
			}
		})
	}
}

func TestPlannerAgentConfigNeverPrintsTheToken(t *testing.T) {
	cfg := platform.PlannerAgentConfig{BaseURL: "http://spray-planner:8000", Token: "s3cr3t", Timeout: time.Minute}
	for _, text := range []string{cfg.String(), fmt.Sprintf("%v", cfg), fmt.Sprintf("%+v", cfg)} {
		if strings.Contains(text, "s3cr3t") {
			t.Errorf("%q leaks the token", text)
		}
	}
}
