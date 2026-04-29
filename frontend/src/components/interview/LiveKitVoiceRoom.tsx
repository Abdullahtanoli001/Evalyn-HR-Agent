"use client";

import { useEffect, useState, useCallback } from "react";
import {
  LiveKitRoom,
  RoomAudioRenderer,
  useVoiceAssistant,
  useRoomContext,
} from "@livekit/components-react";
import "@livekit/components-styles";

interface LiveKitTokenResponse {
  token: string;
  room: string;
  url: string;
}

interface VoiceState {
  isAgentSpeaking: boolean;
  isUserSpeaking: boolean;
  agentState: string;
}

interface Props {
  interviewToken: string;
  onVoiceStateChange?: (state: VoiceState) => void;
  onAgentMessage?: (message: string) => void;
  apiBaseUrl?: string;
}

// Inner component — must be rendered inside <LiveKitRoom>
function VoiceAssistantInner({ onVoiceStateChange }: { onVoiceStateChange?: (s: VoiceState) => void }) {
  const { state: agentState, audioTrack } = useVoiceAssistant();

  useEffect(() => {
    if (!onVoiceStateChange) return;
    onVoiceStateChange({
      isAgentSpeaking: agentState === "speaking",
      isUserSpeaking: agentState === "listening",
      agentState: agentState ?? "idle",
    });
  }, [agentState, onVoiceStateChange]);

  return <RoomAudioRenderer />;
}

export function LiveKitVoiceRoom({
  interviewToken,
  onVoiceStateChange,
  apiBaseUrl = "http://localhost:2024",
}: Props) {
  const [connectionDetails, setConnectionDetails] = useState<LiveKitTokenResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;

    async function fetchToken() {
      try {
        const res = await fetch(
          `${apiBaseUrl}/api/v1/interviews/${interviewToken}/livekit-token`,
          { method: "POST" }
        );
        if (!res.ok) {
          const body = await res.json().catch(() => ({}));
          throw new Error(body.detail ?? `HTTP ${res.status}`);
        }
        const data: LiveKitTokenResponse = await res.json();
        if (!cancelled) setConnectionDetails(data);
      } catch (err: any) {
        if (!cancelled) setError(err.message ?? "Failed to connect to voice service");
      }
    }

    fetchToken();
    return () => { cancelled = true; };
  }, [interviewToken, apiBaseUrl]);

  if (error) {
    return (
      <div className="text-xs text-red-500 bg-red-50 px-3 py-1.5 rounded-lg border border-red-100">
        Voice service unavailable: {error}
      </div>
    );
  }

  if (!connectionDetails) {
    return (
      <div className="text-xs text-slate-400 animate-pulse">
        Connecting to voice service...
      </div>
    );
  }

  return (
    <LiveKitRoom
      serverUrl={connectionDetails.url}
      token={connectionDetails.token}
      connect={true}
      audio={true}
      video={false}
      // Re-connect automatically on transient network drops
      options={{ adaptiveStream: true, dynacast: true }}
    >
      <VoiceAssistantInner onVoiceStateChange={onVoiceStateChange} />
    </LiveKitRoom>
  );
}
