package fakes

import (
	"context"
	"sync"

	"github.com/bruno-blauzius/agent-planejador-pulverizacao/services/api/internal/usecase"
)

// PlannerAgent is an in-memory usecase.PlannerAgent: it records every message
// and answers Reply, or Err when set.
type PlannerAgent struct {
	Reply usecase.PlannerAgentReply
	Err   error

	mu              sync.Mutex
	ConversationIDs []string
	Messages        []usecase.PlannerAgentMessage
}

// SendMessage implements usecase.PlannerAgent.
func (a *PlannerAgent) SendMessage(_ context.Context, conversationID string, message usecase.PlannerAgentMessage) (usecase.PlannerAgentReply, error) {
	a.mu.Lock()
	defer a.mu.Unlock()
	a.ConversationIDs = append(a.ConversationIDs, conversationID)
	a.Messages = append(a.Messages, message)
	if a.Err != nil {
		return usecase.PlannerAgentReply{}, a.Err
	}
	return a.Reply, nil
}

var _ usecase.PlannerAgent = (*PlannerAgent)(nil)
