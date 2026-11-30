package platform

import (
	"fmt"
	"net/url"
	"strings"
	"time"
)

// Defaults of the planner agent client (ADR 0026). The agent runs in the
// internal network (docker compose, cluster), so plain http is accepted.
const (
	defaultPlannerAgentURL     = "http://spray-planner:8000"
	defaultPlannerAgentTimeout = 60 * time.Second
	// maxPlannerAgentTimeout keeps a stuck agent from holding a request for long.
	maxPlannerAgentTimeout = 5 * time.Minute
)

// PlannerAgentConfig configures the call to the spray-planner agent.
type PlannerAgentConfig struct {
	BaseURL string        // API_PLANNER_AGENT_URL
	Token   string        // API_PLANNER_AGENT_TOKEN, secret shared with the agent; empty disables the planner
	Timeout time.Duration // API_PLANNER_AGENT_TIMEOUT, whole answer of the agent
}

// Enabled reports whether the planner can reach the agent (a token is set).
func (c PlannerAgentConfig) Enabled() bool { return c.Token != "" }

// String never shows the token.
func (c PlannerAgentConfig) String() string {
	return fmt.Sprintf("{BaseURL:%s Token:%s Timeout:%s}", c.BaseURL, redactedIfSet(c.Token), c.Timeout)
}

func redactedIfSet(secret string) string {
	if secret == "" {
		return "<empty>"
	}
	return "<redacted>"
}

// LoadPlannerAgentConfig reads the planner agent configuration:
//
//	API_PLANNER_AGENT_URL      http://spray-planner:8000   (http or https; internal network)
//	API_PLANNER_AGENT_TOKEN    (empty)                     (without it POST /planner/messages answers 502 agent_unavailable)
//	API_PLANNER_AGENT_TIMEOUT  60s                         (at most 5m)
func LoadPlannerAgentConfig(lookup LookupFunc) (PlannerAgentConfig, error) {
	cfg := PlannerAgentConfig{BaseURL: defaultPlannerAgentURL, Timeout: defaultPlannerAgentTimeout}
	if raw, ok := lookup("API_PLANNER_AGENT_URL"); ok {
		baseURL, err := parseServiceURL(raw)
		if err != nil {
			return PlannerAgentConfig{}, fmt.Errorf("invalid API_PLANNER_AGENT_URL %q: %w", raw, err)
		}
		cfg.BaseURL = baseURL
	}
	if raw, ok := lookup("API_PLANNER_AGENT_TOKEN"); ok {
		cfg.Token = strings.TrimSpace(raw)
	}
	if err := readPositiveDuration(lookup, "API_PLANNER_AGENT_TIMEOUT", &cfg.Timeout); err != nil {
		return PlannerAgentConfig{}, err
	}
	if cfg.Timeout > maxPlannerAgentTimeout {
		return PlannerAgentConfig{}, fmt.Errorf("invalid API_PLANNER_AGENT_TIMEOUT %s: must be at most %s", cfg.Timeout, maxPlannerAgentTimeout)
	}
	return cfg, nil
}

// parseServiceURL accepts the URL of a service of the internal network: http
// or https on any host, without query, fragment or credentials.
func parseServiceURL(raw string) (string, error) {
	text := strings.TrimSpace(raw)
	parsed, err := url.Parse(text)
	if err != nil {
		return "", err
	}
	if (parsed.Scheme != "http" && parsed.Scheme != "https") || parsed.Host == "" || parsed.RawQuery != "" || parsed.Fragment != "" || parsed.User != nil {
		return "", fmt.Errorf("must look like http://host:port (no query, fragment or credentials)")
	}
	return strings.TrimRight(text, "/"), nil
}
