'use client';

import { useEffect, useRef, useState } from 'react';
import { ethers } from 'ethers';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import PipelineStatus, { PipelineEvent } from './PipelineStatus';

interface AbiItem {
  type: string;
  name?: string;
  inputs?: { name: string; type: string }[];
  outputs?: { name: string; type: string }[];
  stateMutability?: string;
}

interface PipelineResult {
  source_code: string;
  test_code?: string;
  contract_name: string;
  explanation: string;
  abi: AbiItem[];
  bytecode: string;
  warnings?: string[];
}

interface DeployResult {
  contract_address: string;
  tx_hash?: string;
  block_number?: number;
  gas_used?: number;
  deployer?: string;
  network?: string;
  method?: string;
}

interface ContractSummary {
  id: string;
  name: string;
  state: string;
  runs_count: number;
  max_iterations: number;
  compiled_success: boolean;
  signed_success: boolean;
  deployed_success: boolean;
  contract_address?: string | null;
  updated_at?: string;
}

const EXAMPLES = [
  'Escrow-based 1v1 Tic-Tac-Toe where players pay an entry fee and the winner takes the pool',
  'Simple token vesting contract with cliff and linear unlock over 12 months',
  'Decentralised raffle where participants buy tickets and a random winner is drawn',
  'Multi-sig wallet requiring 2-of-3 approvals to execute any transaction',
];

const TAB_LABELS = ['Contract', 'Tests', 'ABI'] as const;
type Tab = (typeof TAB_LABELS)[number];

export default function ContractGenerator() {
  const router = useRouter();
  const [prompt, setPrompt] = useState('');
  const [entryName, setEntryName] = useState('');
  const [events, setEvents] = useState<PipelineEvent[]>([]);
  const [result, setResult] = useState<PipelineResult | null>(null);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [contractId, setContractId] = useState<string | null>(null);

  const [wallet, setWallet] = useState<string | null>(null);
  const [deploying, setDeploying] = useState(false);
  const [deployed, setDeployed] = useState<DeployResult | null>(null);

  const [activeTab, setActiveTab] = useState<Tab>('Contract');
  const [constructorArgs, setConstructorArgs] = useState('[]');
  const [entriesOpen, setEntriesOpen] = useState(false);
  const [entries, setEntries] = useState<ContractSummary[]>([]);
  const [entriesLoading, setEntriesLoading] = useState(false);
  const [entriesError, setEntriesError] = useState<string | null>(null);
  const [deletingEntryId, setDeletingEntryId] = useState<string | null>(null);

  const abortRef = useRef<AbortController | null>(null);

  // ── wallet ───────────────────────────────────────────────────────────────

  const connectWallet = async () => {
    if (!window.ethereum) {
      alert('MetaMask not detected. Install it from https://metamask.io');
      return;
    }
    const accounts = (await window.ethereum.request({
      method: 'eth_requestAccounts',
    })) as string[];
    setWallet(accounts[0]);
  };

  // ── generate ─────────────────────────────────────────────────────────────

  const generate = async () => {
    if (!prompt.trim()) return;

    abortRef.current?.abort();
    const ctrl = new AbortController();
    abortRef.current = ctrl;

    setRunning(true);
    setEvents([]);
    setResult(null);
    setError(null);
    setDeployed(null);
    setContractId(null);

    try {
      const res = await fetch('/api/generate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          prompt,
          name: entryName.trim() || undefined,
          max_iterations: 5,
        }),
        signal: ctrl.signal,
      });

      if (!res.ok) throw new Error(`Server error ${res.status}`);

      const reader = res.body!.getReader();
      const decoder = new TextDecoder();
      let buf = '';

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += decoder.decode(value, { stream: true });
        const lines = buf.split('\n');
        buf = lines.pop() ?? '';

        for (const line of lines) {
          if (!line.startsWith('data: ')) continue;
          try {
            const ev: PipelineEvent = JSON.parse(line.slice(6));
            if (ev.type === 'stream_end') continue;
            const evWithId = ev as PipelineEvent & { contract_id?: string };
            if (evWithId.contract_id) {
              setContractId(evWithId.contract_id);
            }
            setEvents((prev) => [...prev, ev]);
            if (ev.type === 'pipeline_complete') {
              setResult(ev.data as unknown as PipelineResult);
            }
            if (ev.type === 'pipeline_failed') {
              setError((ev.data as { message: string }).message);
            }
          } catch {
            // partial JSON chunk — ignore
          }
        }
      }
    } catch (e: unknown) {
      if ((e as Error).name !== 'AbortError') {
        setError((e as Error).message);
      }
    } finally {
      setRunning(false);
      if (entriesOpen) {
        void loadEntries();
      }
    }
  };

  // ── deploy — MetaMask ─────────────────────────────────────────────────────

  const deployMetaMask = async () => {
    if (!result) return;
    if (!window.ethereum) {
      alert('MetaMask not detected.');
      return;
    }
    setDeploying(true);
    setDeployed(null);
    setError(null);
    try {
      let args: unknown[] = [];
      try {
        args = JSON.parse(constructorArgs);
      } catch {
        throw new Error('Invalid constructor args JSON');
      }

      const provider = new ethers.BrowserProvider(window.ethereum);
      const signer = await provider.getSigner();
      const factory = new ethers.ContractFactory(result.abi as ethers.InterfaceAbi, result.bytecode, signer);
      const contract = await factory.deploy(...args);
      await contract.waitForDeployment();
      const addr = await contract.getAddress();
      const txHash = contract.deploymentTransaction()?.hash;
      const network = await provider.getNetwork();
      const signerAddress = await signer.getAddress();

      setDeployed({
        contract_address: addr,
        tx_hash: txHash,
        network: network.name || network.chainId.toString(),
        method: 'MetaMask',
      });

      if (contractId) {
        await fetch(`/api/contracts/${contractId}/mark-deployed`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            contract_address: addr,
            network: network.name || network.chainId.toString(),
            tx_hash: txHash,
            chain_id: Number(network.chainId),
            deployer_address: signerAddress,
            deploy_method: 'metamask',
            signed_success: true,
          }),
        });
        if (entriesOpen) {
          void loadEntries();
        }
      }
    } catch (e: unknown) {
      setError((e as Error).message);
    } finally {
      setDeploying(false);
    }
  };

  // ── copy helpers ──────────────────────────────────────────────────────────

  const copy = (text: string) => navigator.clipboard.writeText(text);

  // ── persisted entries drawer ──────────────────────────────────────────────

  const loadEntries = async () => {
    setEntriesLoading(true);
    setEntriesError(null);
    try {
      const res = await fetch('/api/contracts?limit=200&offset=0', { cache: 'no-store' });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail ?? 'Failed to load entries');
      setEntries(data as ContractSummary[]);
    } catch (e: unknown) {
      setEntriesError((e as Error).message);
    } finally {
      setEntriesLoading(false);
    }
  };

  const openEntriesDrawer = async () => {
    setEntriesOpen(true);
    if (entries.length === 0) {
      await loadEntries();
    }
  };

  useEffect(() => {
    const openFromQuery = () => {
      const panel = new URLSearchParams(window.location.search).get('panel');
      if (panel === 'db') {
        void openEntriesDrawer();
      }
    };
    const handleOpenDbEvent = () => {
      void openEntriesDrawer();
    };

    openFromQuery();
    window.addEventListener('open-db-entries', handleOpenDbEvent);
    return () => window.removeEventListener('open-db-entries', handleOpenDbEvent);
  }, []);

  const deleteEntry = async (id: string) => {
    setDeletingEntryId(id);
    setEntriesError(null);
    try {
      const res = await fetch(`/api/contracts/${id}`, { method: 'DELETE' });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail ?? 'Failed to delete entry');
      setEntries((prev) => prev.filter((entry) => entry.id !== id));
      if (contractId === id) {
        setContractId(null);
      }
    } catch (e: unknown) {
      setEntriesError((e as Error).message);
    } finally {
      setDeletingEntryId(null);
    }
  };

  const openEntryPreview = (id: string) => {
    setEntriesOpen(false);
    router.push(`/contracts?id=${encodeURIComponent(id)}`);
  };

  // ── render ────────────────────────────────────────────────────────────────

  const hasConstructorArgs =
    result?.abi?.some(
      (x) => x.type === 'constructor' && (x.inputs?.length ?? 0) > 0
    ) ?? false;

  return (
    <div className="text-slate-200 font-mono">
      <div className="max-w-7xl mx-auto px-4 py-4">
        <div className="mb-4 rounded-lg border border-slate-800 bg-slate-900/60 px-4 py-3 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-sm font-semibold text-white">Smart Contract Generator</h1>
            <p className="text-[11px] text-slate-500">
              Generate, review, compile, and deploy with wallet signing.
            </p>
          </div>
          {wallet ? (
            <div className="flex items-center gap-1.5 px-2.5 py-1 rounded border border-green-700/50 bg-green-900/20 text-[11px] text-green-300">
              <span className="w-1.5 h-1.5 rounded-full bg-green-400" />
              {wallet.slice(0, 6)}…{wallet.slice(-4)}
            </div>
          ) : (
            <button
              onClick={connectWallet}
              className="px-2.5 py-1 rounded border border-orange-500/40 bg-orange-500/10 text-orange-300 text-xs hover:bg-orange-500/20 transition"
            >
              Connect MetaMask
            </button>
          )}
        </div>
      </div>

      <div className="max-w-7xl mx-auto px-4 pb-4 grid grid-cols-1 lg:grid-cols-2 gap-6">

        {/* ── Left panel ────────────────────────────────────────────────── */}
        <div className="flex flex-col gap-4">

          {/* Prompt card */}
          <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-4">
            <label className="text-xs text-slate-500 uppercase tracking-wider mb-2 block">
              Contract description
            </label>
            <input
              value={entryName}
              onChange={(e) => setEntryName(e.target.value)}
              placeholder="Saved entry name (optional)"
              className="w-full mb-2 bg-slate-950 border border-slate-700 rounded-lg px-3 py-2 text-sm text-slate-200 placeholder-slate-600 focus:outline-none focus:border-violet-600 transition"
            />
            <textarea
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              rows={5}
              placeholder="Describe the smart contract you want to generate…"
              className="w-full bg-slate-950 border border-slate-700 rounded-lg p-3 text-sm text-slate-200 placeholder-slate-600 resize-none focus:outline-none focus:border-violet-600 transition"
            />

            {/* Examples */}
            <div className="mt-2">
              <span className="text-xs text-slate-600">Examples: </span>
              {EXAMPLES.map((ex, i) => (
                <button
                  key={i}
                  onClick={() => setPrompt(ex)}
                  className="text-xs text-violet-500 hover:text-violet-300 mr-3 transition underline underline-offset-2"
                >
                  #{i + 1}
                </button>
              ))}
            </div>

            <button
              onClick={generate}
              disabled={running || !prompt.trim()}
              className="mt-3 w-full py-2.5 rounded-lg bg-violet-600 hover:bg-violet-500 disabled:bg-slate-700 disabled:text-slate-500 disabled:cursor-not-allowed text-white font-semibold text-sm transition flex items-center justify-center gap-2"
            >
              {running ? (
                <>
                  <span className="inline-block w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin" />
                  Generating…
                </>
              ) : (
                '⚡ Generate Contract'
              )}
            </button>
          </div>

          {/* Pipeline status */}
          <PipelineStatus events={events} running={running} />

          {/* Error */}
          {error && (
            <div className="rounded-lg border border-red-800 bg-red-950/40 px-4 py-3 text-red-300 text-sm">
              <span className="font-semibold">Error: </span>{error}
            </div>
          )}

          {/* Deploy panel */}
          {result && (
            <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-4 space-y-3">
              <div className="text-xs text-slate-500 uppercase tracking-wider mb-1">
                Deploy {result.contract_name}
              </div>
              {contractId && (
                <div className="text-[11px] text-slate-500">
                  Entry ID: <span className="text-slate-300">{contractId}</span>
                </div>
              )}

              {result.explanation && (
                <p className="text-xs text-slate-400 leading-relaxed">{result.explanation}</p>
              )}

              {/* Constructor args (only shown when needed) */}
              {hasConstructorArgs && (
                <div>
                  <label className="text-xs text-slate-500 block mb-1">
                    Constructor args (JSON array)
                  </label>
                  <input
                    value={constructorArgs}
                    onChange={(e) => setConstructorArgs(e.target.value)}
                    placeholder="[]"
                    className="w-full bg-slate-950 border border-slate-700 rounded px-3 py-1.5 text-xs focus:outline-none focus:border-violet-600 transition"
                  />
                </div>
              )}

              <div className="grid grid-cols-1 gap-2">
                <button
                  onClick={deployMetaMask}
                  disabled={deploying || !wallet}
                  title={!wallet ? 'Connect MetaMask first' : ''}
                  className="py-2 px-4 rounded-lg bg-orange-500/15 border border-orange-500/30 text-orange-300 hover:bg-orange-500/25 disabled:opacity-40 disabled:cursor-not-allowed text-sm transition flex items-center justify-center gap-2"
                >
                  🦊 Deploy via MetaMask
                  {!wallet && <span className="text-xs opacity-60">(connect first)</span>}
                </button>
                <div className="py-2 px-3 rounded-lg bg-slate-900 border border-slate-800 text-slate-500 text-xs">
                  Standalone backend deploy is disabled. Use MetaMask signing only.
                </div>
              </div>

              {/* Deployed result */}
              {deployed && (
                <div className="mt-2 rounded-lg border border-green-800 bg-green-950/30 p-3 text-xs space-y-1">
                  <div className="text-green-300 font-semibold">✓ Deployed successfully</div>
                  <div className="flex items-center gap-2 text-slate-400">
                    <span>Address:</span>
                    <span className="text-green-300 font-mono">{deployed.contract_address}</span>
                    <button
                      onClick={() => copy(deployed.contract_address)}
                      className="text-slate-600 hover:text-slate-300 transition text-xs"
                    >
                      📋
                    </button>
                  </div>
                  {deployed.tx_hash && (
                    <div className="text-slate-500">
                      TX: {deployed.tx_hash.slice(0, 20)}…
                    </div>
                  )}
                  {deployed.network && (
                    <div className="text-slate-500">Network: {deployed.network}</div>
                  )}
                </div>
              )}
            </div>
          )}
        </div>

        {/* ── Right panel ───────────────────────────────────────────────── */}
        <div className="flex flex-col gap-4">
          {result ? (
            <div className="rounded-lg border border-slate-800 bg-slate-900/60 overflow-hidden flex flex-col" style={{ minHeight: '60vh' }}>
              {/* Tabs */}
              <div className="flex border-b border-slate-800 bg-slate-900">
                {TAB_LABELS.map((tab) => (
                  <button
                    key={tab}
                    onClick={() => setActiveTab(tab)}
                    className={`px-4 py-2 text-xs font-medium transition border-b-2 ${
                      activeTab === tab
                        ? 'border-violet-500 text-violet-300'
                        : 'border-transparent text-slate-500 hover:text-slate-300'
                    }`}
                  >
                    {tab}
                  </button>
                ))}
                <div className="ml-auto flex items-center gap-2 px-3">
                  <button
                    onClick={() =>
                      copy(
                        activeTab === 'ABI'
                          ? JSON.stringify(result.abi, null, 2)
                          : activeTab === 'Tests'
                          ? result.test_code ?? ''
                          : result.source_code
                      )
                    }
                    className="text-xs text-slate-500 hover:text-slate-300 transition"
                  >
                    📋 Copy
                  </button>
                </div>
              </div>

              {/* Code area */}
              <pre className="flex-1 overflow-auto p-4 text-xs leading-relaxed text-slate-300">
                {activeTab === 'Contract' && result.source_code}
                {activeTab === 'Tests' && (result.test_code || '// No test code generated')}
                {activeTab === 'ABI' && JSON.stringify(result.abi, null, 2)}
              </pre>

              {/* Warnings */}
              {result.warnings && result.warnings.length > 0 && (
                <div className="border-t border-slate-800 px-4 py-2 text-xs text-yellow-500/80">
                  ⚠ {result.warnings.length} compiler warning{result.warnings.length > 1 ? 's' : ''}
                </div>
              )}
            </div>
          ) : (
            <div className="rounded-lg border border-dashed border-slate-800 flex items-center justify-center text-slate-700 text-sm" style={{ minHeight: '60vh' }}>
              <div className="text-center space-y-2">
                <div className="text-4xl">📄</div>
                <div>Generated contract will appear here</div>
              </div>
            </div>
          )}
        </div>
      </div>

      {entriesOpen && (
        <button
          onClick={() => setEntriesOpen(false)}
          className="fixed inset-0 z-40 bg-black/45"
          aria-label="Close DB entries drawer"
        />
      )}

      <aside
        className={`fixed inset-y-0 right-0 z-50 w-full max-w-sm border-l border-slate-700 bg-slate-950/95 backdrop-blur transform transition-transform duration-300 ${
          entriesOpen ? 'translate-x-0' : 'translate-x-full'
        }`}
      >
        <div className="h-full flex flex-col">
          <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between">
            <div>
              <div className="text-sm font-semibold text-white">Database Entries</div>
              <div className="text-[11px] text-slate-500">Manual refresh only</div>
            </div>
            <button
              onClick={() => setEntriesOpen(false)}
              className="px-2 py-1 rounded border border-slate-700 text-slate-300 hover:bg-slate-800 text-xs"
            >
              Close
            </button>
          </div>

          <div className="px-3 py-3 border-b border-slate-800 flex items-center gap-2">
            <button
              onClick={() => void loadEntries()}
              disabled={entriesLoading}
              className="flex-1 py-1.5 rounded border border-cyan-600/40 bg-cyan-600/10 text-cyan-300 hover:bg-cyan-600/20 text-xs disabled:opacity-40"
            >
              {entriesLoading ? 'Refreshing...' : 'Refresh List'}
            </button>
            <Link
              href="/contracts"
              className="py-1.5 px-2 rounded border border-slate-700 text-slate-300 hover:bg-slate-800 text-xs"
            >
              Open Lab
            </Link>
          </div>

          {entriesError && (
            <div className="mx-3 mt-3 rounded border border-red-800 bg-red-950/40 px-2 py-1.5 text-[11px] text-red-300">
              {entriesError}
            </div>
          )}

          <div className="flex-1 overflow-y-auto px-3 py-3 space-y-2">
            {entries.length === 0 && !entriesLoading && (
              <div className="text-xs text-slate-600 border border-dashed border-slate-800 rounded p-3">
                No entries loaded yet. Click Refresh List.
              </div>
            )}

            {entries.map((entry) => (
              <div key={entry.id} className="rounded border border-slate-800 bg-slate-900/70 p-3">
                <div className="flex items-start justify-between gap-2">
                  <button
                    onClick={() => openEntryPreview(entry.id)}
                    className="min-w-0 text-left flex-1 rounded border border-transparent hover:border-cyan-800/70 hover:bg-slate-900/90 p-1 -m-1 transition"
                  >
                    <div className="text-xs font-semibold text-slate-100 truncate">{entry.name}</div>
                    <div className="text-[11px] text-slate-500">{entry.state}</div>
                    <div className="text-[11px] text-slate-500">
                      Runs {entry.runs_count}/{entry.max_iterations}
                    </div>
                    <div className="mt-2 flex items-center gap-1.5 flex-wrap">
                      <span
                        className={`px-1.5 py-0.5 rounded text-[10px] border ${
                          entry.compiled_success
                            ? 'border-green-700 bg-green-900/25 text-green-300'
                            : 'border-slate-700 bg-slate-900 text-slate-500'
                        }`}
                      >
                        compiled {entry.compiled_success ? 'yes' : 'no'}
                      </span>
                      <span
                        className={`px-1.5 py-0.5 rounded text-[10px] border ${
                          entry.deployed_success
                            ? 'border-cyan-700 bg-cyan-900/25 text-cyan-300'
                            : 'border-slate-700 bg-slate-900 text-slate-500'
                        }`}
                      >
                        deployed {entry.deployed_success ? 'yes' : 'no'}
                      </span>
                    </div>
                    <div className="mt-2 text-[11px] text-cyan-400">Open preview</div>
                  </button>
                  <button
                    onClick={(e) => {
                      e.stopPropagation();
                      void deleteEntry(entry.id);
                    }}
                    disabled={deletingEntryId === entry.id}
                    className="px-2 py-1 rounded border border-red-700 bg-red-900/25 text-red-300 text-[11px] hover:bg-red-900/40 disabled:opacity-40"
                  >
                    {deletingEntryId === entry.id ? 'Deleting...' : 'Delete'}
                  </button>
                </div>

                <div className="mt-2 text-[11px] text-slate-600 break-all">
                  ID: <span className="text-slate-500">{entry.id}</span>
                </div>
                {entry.contract_address && (
                  <div className="mt-1 text-[11px] text-green-400 break-all">{entry.contract_address}</div>
                )}
              </div>
            ))}
          </div>
        </div>
      </aside>
    </div>
  );
}
