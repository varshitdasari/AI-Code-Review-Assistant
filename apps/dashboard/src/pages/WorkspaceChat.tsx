import { FormEvent, useEffect, useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Hash, LockKeyhole, MessageCircle, Plus, Send, Users } from 'lucide-react';
import { ApiError, workspaceApi, type WorkspaceMessage } from '../lib/api';
import PageHeader from '../components/PageHeader';
import { ErrorState, LoadingState } from '../components/QueryStates';

function wsUrl(path: string) {
  const scheme = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  return `${scheme}//${window.location.host}${path}`;
}

export default function WorkspaceChat({ role = 'reviewer' }: { role?: string }) {
  const canSendMessages = role !== 'viewer';
  const queryClient = useQueryClient();
  const channelsQuery = useQuery({ queryKey: ['workspace-chat-channels'], queryFn: workspaceApi.channels });
  const peopleQuery = useQuery({ queryKey: ['workspace-people'], queryFn: workspaceApi.people });
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [message, setMessage] = useState('');
  const [personIds, setPersonIds] = useState<string[]>([]);
  const [channelName, setChannelName] = useState('');
  const [privateChannel, setPrivateChannel] = useState(false);
  const [channelMembers, setChannelMembers] = useState<number[]>([]);
  const [notice, setNotice] = useState('');
  const channels = channelsQuery.data?.items ?? [];
  const selectedChannel = channels.find((channel) => channel.id === selectedId) ?? channels[0] ?? null;
  const selectedChannelId = selectedChannel?.id ?? null;
  const messagesQuery = useQuery({
    queryKey: ['workspace-chat-messages', selectedChannelId],
    queryFn: () => workspaceApi.messages(selectedChannelId as number),
    enabled: selectedChannelId !== null,
  });

  useEffect(() => {
    if (selectedId === null && channels.length) setSelectedId(channels[0].id);
    else if (selectedId !== null && channels.length && !channels.some((item) => item.id === selectedId)) setSelectedId(channels[0].id);
  }, [channels, selectedId]);

  useEffect(() => {
    if (!selectedChannelId) return;
    const socket = new WebSocket(wsUrl(`/ws/workspace/chat/${selectedChannelId}`));
    const heartbeat = window.setInterval(() => {
      if (socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ type: 'heartbeat' }));
    }, 20000);
    socket.onmessage = (event) => {
      try {
        const payload = JSON.parse(String(event.data)) as { type?: string; message?: WorkspaceMessage };
        if (payload.type === 'message' && payload.message) {
          queryClient.setQueryData<{ items: WorkspaceMessage[]; has_more: boolean }>(
            ['workspace-chat-messages', selectedChannelId], (current) => {
              if (!current || current.items.some((item) => item.id === payload.message?.id)) return current;
              return { ...current, items: [...current.items, payload.message as WorkspaceMessage] };
            },
          );
        }
      } catch { /* Ignore malformed pub/sub messages; durable history remains available over HTTP. */ }
    };
    return () => { window.clearInterval(heartbeat); socket.close(); };
  }, [selectedChannelId, queryClient]);

  const sendMutation = useMutation({
    mutationFn: (body: string) => workspaceApi.sendMessage(selectedChannelId as number, body),
    onSuccess: (created) => {
      queryClient.setQueryData<{ items: WorkspaceMessage[]; has_more: boolean }>(
        ['workspace-chat-messages', selectedChannelId], (current) => {
          if (!current || current.items.some((item) => item.id === created.id)) return current;
          return { ...current, items: [...current.items, created] };
        },
      );
      setMessage(''); setNotice('');
    },
    onError: (error) => setNotice(error instanceof ApiError ? error.message : 'Message could not be sent.'),
  });
  const createChannelMutation = useMutation({
    mutationFn: () => workspaceApi.createChannel(channelName, privateChannel, channelMembers),
    onSuccess: async (created) => {
      setChannelName(''); setPrivateChannel(false); setChannelMembers([]);
      await queryClient.invalidateQueries({ queryKey: ['workspace-chat-channels'] });
      setSelectedId(created.id); setNotice('Channel created.');
    },
    onError: (error) => setNotice(error instanceof ApiError ? error.message : 'Channel could not be created.'),
  });
  const directMutation = useMutation({
    mutationFn: () => workspaceApi.openDirect(personIds.map(Number)),
    onSuccess: async (result) => {
      await queryClient.invalidateQueries({ queryKey: ['workspace-chat-channels'] });
      setSelectedId(result.id); setPersonIds([]); setNotice('Private conversation opened.');
    },
    onError: (error) => setNotice(error instanceof ApiError ? error.message : 'Conversation could not be opened.'),
  });

  function submitMessage(event: FormEvent) {
    event.preventDefault();
    const trimmed = message.trim();
    if (trimmed && selectedChannelId) sendMutation.mutate(trimmed);
  }

  const grouped = useMemo(() => ({
    channels: channels.filter((item) => item.type !== 'direct'),
    direct: channels.filter((item) => item.type === 'direct'),
  }), [channels]);

  if (channelsQuery.isLoading) return <LoadingState message="Loading team conversations…" />;
  if (channelsQuery.isError) return <ErrorState message="Team conversations are unavailable." onRetry={() => void channelsQuery.refetch()} />;

  return <>
    <PageHeader eyebrow="TEAM COLLABORATION" title="Team chat" description="Talk through reviews, ideas and engineering work in shared channels or private conversations." />
    <div className="chat-layout">
      <aside className="chat-rail panel">
        <div className="chat-rail-heading"><strong>Channels</strong><span>{grouped.channels.length}</span></div>
        {grouped.channels.map((item) => <button key={item.id} className={`chat-channel ${selectedChannelId === item.id ? 'selected' : ''}`} onClick={() => setSelectedId(item.id)} type="button">
          {item.type === 'private' ? <LockKeyhole size={15} /> : <Hash size={15} />}<span>{item.name}</span>
        </button>)}
        <div className="chat-rail-heading direct-heading"><strong>Direct messages</strong><span>{grouped.direct.length}</span></div>
        {grouped.direct.map((item) => <button key={item.id} className={`chat-channel ${selectedChannelId === item.id ? 'selected' : ''}`} onClick={() => setSelectedId(item.id)} type="button">
          <MessageCircle size={15} /><span>{item.participants?.map((person) => person.display_name).join(', ') || 'Direct conversation'}</span>
        </button>)}
        {role !== 'viewer' && <details className="chat-create-details"><summary><Plus size={14} /> New channel</summary>
          <form className="workspace-form compact-form" onSubmit={(event) => { event.preventDefault(); createChannelMutation.mutate(); }}>
            <label>Channel name<input value={channelName} onChange={(event) => setChannelName(event.target.value)} minLength={2} maxLength={80} required /></label>
            <label className="inline-check"><input type="checkbox" checked={privateChannel} onChange={(event) => setPrivateChannel(event.target.checked)} /> Private channel</label>
            {privateChannel && <label>Members<select multiple value={channelMembers.map(String)} onChange={(event) => setChannelMembers(Array.from(event.target.selectedOptions).map((option) => Number(option.value)))}>
              {(peopleQuery.data?.items ?? []).map((person) => <option key={person.id} value={person.id}>{person.display_name}</option>)}
            </select></label>}
            <button className="button-secondary full-width" disabled={createChannelMutation.isPending} type="submit">Create channel</button>
          </form>
        </details>}
        <div className="chat-new-dm">
          <label>Start a private conversation<select multiple value={personIds} onChange={(event) => setPersonIds(Array.from(event.target.selectedOptions).map((option) => option.value))}>
            {(peopleQuery.data?.items ?? []).map((person) => <option key={person.id} value={person.id}>{person.display_name} · @{person.username}</option>)}
          </select></label>
          <p className="muted-small">Select one teammate for a direct message or several for a small group.</p>
          <button className="button-secondary full-width" disabled={!personIds.length || personIds.length > 9 || directMutation.isPending} onClick={() => directMutation.mutate()} type="button"><Users size={14} /> Open private conversation</button>
        </div>
      </aside>
      <section className="chat-conversation panel">
        {selectedChannel ? <>
          <header className="chat-conversation-header"><div><div className="chat-title-line">{selectedChannel.type === 'direct' ? <MessageCircle size={17} /> : selectedChannel.type === 'private' ? <LockKeyhole size={17} /> : <Hash size={17} />}<h2>{selectedChannel.type === 'direct' ? (selectedChannel.participants?.map((person) => person.display_name).join(', ') || 'Direct conversation') : selectedChannel.name}</h2></div><p>{selectedChannel.type === 'direct' ? 'Private conversation' : selectedChannel.type === 'private' ? 'Private channel' : 'Visible to workspace members'}</p></div></header>
          <div className="chat-message-list" aria-live="polite">
            {messagesQuery.isLoading && <LoadingState message="Loading messages…" />}
            {messagesQuery.isError && <ErrorState message="Messages could not be loaded." onRetry={() => void messagesQuery.refetch()} />}
            {!messagesQuery.isLoading && messagesQuery.data?.items.length === 0 && <div className="chat-empty"><MessageCircle size={25} /><strong>No messages yet</strong><span>Start the conversation with your team.</span></div>}
            {messagesQuery.data?.items.map((item) => <article key={item.id} className="chat-message"><div className="chat-message-avatar">{item.sender.display_name.slice(0, 1).toUpperCase()}</div><div className="chat-message-content"><div className="chat-message-meta"><strong>{item.sender.display_name}</strong><span>@{item.sender.username}</span><time>{new Date(item.created_at).toLocaleString()}</time></div><p>{item.body}</p></div></article>)}
          </div>
          {canSendMessages ? <form className="chat-compose" onSubmit={submitMessage}><input aria-label="Write a message" placeholder="Message the team…" value={message} onChange={(event) => setMessage(event.target.value)} maxLength={8000} /><button className="button-primary" disabled={!message.trim() || sendMutation.isPending} type="submit"><Send size={15} /> Send</button></form> : <p className="muted-small chat-read-only">Your Viewer role is read-only. You can follow conversations but cannot send messages.</p>}
          {notice && <div className="notice-inline" role="status">{notice}</div>}
        </> : <div className="chat-empty"><MessageCircle size={28} /><strong>Select a conversation</strong><span>Choose a channel or start a direct message.</span></div>}
      </section>
    </div>
  </>;
}
