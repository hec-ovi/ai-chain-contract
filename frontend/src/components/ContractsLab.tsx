'use client';

import { useEffect, useMemo, useState } from 'react';
import { ethers } from 'ethers';

type AbiInput = {
  name?: string;
  type: string;
};

type AbiEntry = {
  type: string;
  name?: string;
  inputs?: AbiInput[];
  outputs?: AbiInput[];
  stateMutability?: string;
};

type ContractSummary = {
  id: string;
  name: string;
  prompt: string;
  state: string;
  runs_count: number;
  max_iterations: number;
  contract_name?: string | null;
  compiled_success: boolean;
  signed_success: boolean;
  deployed_success: boolean;
  deployed_network?: string | null;
  contract_address?: string | null;
  deploy_tx_hash?: string | null;
  deploy_method?: string | null;
  last_error?: string | null;
  created_at: string;
  updated_at: string;
};

type ContractDetail = ContractSummary & {
  source_code?: string | null;
  test_code?: string | null;
  explanation?: string | null;
  abi?: AbiEntry[] | null;
  bytecode?: string | null;
  compile_errors?: string[];
  compile_warnings?: string[];
  deployer_address?: string | null;
  deployed_chain_id?: number | null;
};

const MANUAL_REFRESH_NOTE = 'Manual refresh only. No auto-polling.';

function stringifyResult(value: unknown): string {
  if (typeof value === 'string') return value;
  try {
    return JSON.stringify(
      value,
      (_key, inner) => (typeof inner === 'bigint' ? inner.toString() : inner),
      2,
    );
  } catch {
    return String(value);
  }
}

function parseArg(raw: string, solidityType: string): unknown {
  const value = raw.trim();
  if (solidityType.endsWith('[]')) {
    return value ? JSON.parse(value) : [];
  }
  if (solidityType.startsWith('uint') || solidityType.startsWith('int')) {
    if (!value) return BigInt(0);
    return BigInt(value);
  }
  if (solidityType === 'bool') {
    return value.toLowerCase() === 'true' || value === '1';
  }
  if (solidityType.startsWith('tuple')) {
    return value ? JSON.parse(value) : {};
  }
  return value;
}

export default function ContractsLab() {
  const [selectedFromQuery, setSelectedFromQuery] = useState<string | null>(null);

  const [wallet, setWallet] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [list, setList] = useState<ContractSummary[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [selected, setSelected] = useState<ContractDetail | null>(null);

  const [newName, setNewName] = useState('');
  const [newPrompt, setNewPrompt] = useState('');
  const [newMaxIterations, setNewMaxIterations] = useState(5);

  const [fnInputs, setFnInputs] = useState<Record<string, string[]>>({});
  const [fnOutputs, setFnOutputs] = useState<Record<string, string>>({});
  const [busyFunction, setBusyFunction] = useState<string | null>(null);

  useEffect(() => {
    const id = new URLSearchParams(window.location.search).get('id');
    if (id) setSelectedFromQuery(id);
  }, []);

  const connectWallet = async () => {
    if (!window.ethereum) {
      setError('MetaMask not detected.');
      return;
    }
    const provider = new ethers.BrowserProvider(window.ethereum);
    const signer = await provider.getSigner();
    const addr = await signer.getAddress();
    setWallet(addr);
    setError(null);
  };

  const refreshList = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetch('/api/contracts?limit=200&offset=0', { cache: 'no-store' });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail ?? 'Failed to load contracts');
      setList(data as ContractSummary[]);
    } catch (e: unknown) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  };

  const refreshSelected = async () => {
    if (!selectedId) return;
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(`/api/contracts/${selectedId}`, { cache: 'no-store' });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail ?? 'Failed to load contract');
      setSelected(data as ContractDetail);
    } catch (e: unknown) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  };

  const onSelect = async (id: string) => {
    setSelectedId(id);
    setFnInputs({});
    setFnOutputs({});
    setBusyFunction(null);
    setSelected(null);
    setError(null);
    setLoading(true);
    try {
      const res = await fetch(`/api/contracts/${id}`, { cache: 'no-store' });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail ?? 'Failed to load contract');
      setSelected(data as ContractDetail);
    } catch (e: unknown) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (!selectedFromQuery) return;
    if (selectedId === selectedFromQuery && selected?.id === selectedFromQuery) return;
    if (list.length === 0) {
      void refreshList();
    }
    void onSelect(selectedFromQuery);
  }, [selectedFromQuery, selectedId, selected?.id, list.length]);

  const createEntry = async () => {
    if (!newName.trim()) {
      setError('Entry name is required');
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = await fetch('/api/contracts', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: newName.trim(),
          prompt: newPrompt.trim(),
          max_iterations: newMaxIterations,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail ?? 'Failed to create entry');
      setNewName('');
      setNewPrompt('');
      await refreshList();
      await onSelect((data as ContractDetail).id);
    } catch (e: unknown) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  };

  const deleteSelected = async () => {
    if (!selectedId) return;
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(`/api/contracts/${selectedId}`, { method: 'DELETE' });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail ?? 'Delete failed');
      setSelectedId(null);
      setSelected(null);
      setFnInputs({});
      setFnOutputs({});
      await refreshList();
    } catch (e: unknown) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  };

  const functions = useMemo(() => {
    const abi = selected?.abi ?? [];
    return abi.filter((item) => item.type === 'function' && item.name);
  }, [selected?.abi]);

  const setFnInputValue = (signature: string, idx: number, value: string) => {
    setFnInputs((prev) => {
      const row = [...(prev[signature] ?? [])];
      row[idx] = value;
      return { ...prev, [signature]: row };
    });
  };

  const runFunction = async (fn: AbiEntry) => {
    if (!selected?.contract_address) {
      setError('This contract entry has no deployed contract address.');
      return;
    }
    if (!window.ethereum) {
      setError('MetaMask not detected.');
      return;
    }
    if (!fn.name) return;

    const signature = `${fn.name}(${(fn.inputs ?? []).map((input) => input.type).join(',')})`;
    const rawArgs = fnInputs[signature] ?? [];
    let args: unknown[] = [];
    try {
      args = (fn.inputs ?? []).map((input, index) => parseArg(rawArgs[index] ?? '', input.type));
    } catch (e: unknown) {
      setError(`Invalid args for ${signature}: ${(e as Error).message}`);
      return;
    }

    setBusyFunction(signature);
    setError(null);
    try {
      const provider = new ethers.BrowserProvider(window.ethereum);
      const mutability = fn.stateMutability ?? '';
      const isRead = mutability === 'view' || mutability === 'pure';
      if (isRead) {
        const contract = new ethers.Contract(
          selected.contract_address,
          selected.abi as ethers.InterfaceAbi,
          provider,
        );
        const method = contract.getFunction(signature);
        const out = await method(...args);
        setFnOutputs((prev) => ({ ...prev, [signature]: stringifyResult(out) }));
      } else {
        const signer = await provider.getSigner();
        const contract = new ethers.Contract(
          selected.contract_address,
          selected.abi as ethers.InterfaceAbi,
          signer,
        );
        const method = contract.getFunction(signature);
        const tx = await method(...args);
        const receipt = await tx.wait();
        setFnOutputs((prev) => ({
          ...prev,
          [signature]: `tx=${tx.hash}\nblock=${receipt?.blockNumber ?? 'pending'}`,
        }));
      }
    } catch (e: unknown) {
      setError((e as Error).message);
      setFnOutputs((prev) => ({ ...prev, [signature]: `Error: ${(e as Error).message}` }));
    } finally {
      setBusyFunction(null);
    }
  };

  return (
    <div className="text-slate-200 font-mono">
      <div className="max-w-7xl mx-auto px-4 py-4">
        <div className="mb-4 rounded-lg border border-slate-800 bg-slate-900/60 px-4 py-3 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-sm font-semibold text-white">Contracts Lab</h1>
            <p className="text-[11px] text-slate-500">
              Inspect saved entries, check status, and run ABI functions.
            </p>
          </div>
          {wallet ? (
            <span className="px-2.5 py-1 rounded border border-green-700/50 bg-green-900/20 text-[11px] text-green-300">
              {wallet.slice(0, 6)}…{wallet.slice(-4)}
            </span>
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

      <div className="max-w-7xl mx-auto px-4 pb-4 grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-4 space-y-3">
          <div className="text-xs uppercase tracking-wide text-slate-500">Registry</div>
          <div className="text-[11px] text-slate-600">{MANUAL_REFRESH_NOTE}</div>
          <button
            onClick={refreshList}
            disabled={loading}
            className="w-full py-2 rounded bg-violet-600/20 border border-violet-500/30 text-violet-200 hover:bg-violet-600/30 text-xs transition disabled:opacity-40"
          >
            Refresh Contracts
          </button>

          <div className="pt-2 border-t border-slate-800 space-y-2">
            <div className="text-xs text-slate-500 uppercase tracking-wide">Create Entry</div>
            <input
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              placeholder="Entry name"
              className="w-full bg-slate-950 border border-slate-700 rounded px-2 py-1.5 text-xs focus:outline-none focus:border-violet-600"
            />
            <textarea
              value={newPrompt}
              onChange={(e) => setNewPrompt(e.target.value)}
              rows={3}
              placeholder="Prompt (optional)"
              className="w-full bg-slate-950 border border-slate-700 rounded px-2 py-1.5 text-xs focus:outline-none focus:border-violet-600 resize-none"
            />
            <input
              type="number"
              min={1}
              max={10}
              value={newMaxIterations}
              onChange={(e) => setNewMaxIterations(Number(e.target.value))}
              className="w-full bg-slate-950 border border-slate-700 rounded px-2 py-1.5 text-xs focus:outline-none focus:border-violet-600"
            />
            <button
              onClick={createEntry}
              disabled={loading}
              className="w-full py-2 rounded bg-cyan-600/20 border border-cyan-500/30 text-cyan-200 hover:bg-cyan-600/30 text-xs transition disabled:opacity-40"
            >
              Save Entry
            </button>
          </div>

          <div className="pt-2 border-t border-slate-800">
            <div className="text-xs text-slate-500 uppercase tracking-wide mb-2">Entries</div>
            <div className="space-y-2 max-h-[50vh] overflow-auto pr-1">
              {list.map((item) => (
                <button
                  key={item.id}
                  onClick={() => onSelect(item.id)}
                  className={`w-full text-left p-2 rounded border text-xs transition ${
                    selectedId === item.id
                      ? 'border-violet-500 bg-violet-900/20'
                      : 'border-slate-700 bg-slate-950 hover:border-slate-500'
                  }`}
                >
                  <div className="font-semibold text-slate-200">{item.name}</div>
                  <div className="text-slate-500 truncate">{item.state}</div>
                  {item.contract_address && (
                    <div className="text-[11px] text-green-400 truncate">{item.contract_address}</div>
                  )}
                </button>
              ))}
              {list.length === 0 && (
                <div className="text-xs text-slate-600 border border-dashed border-slate-800 rounded p-2">
                  No entries loaded. Click refresh.
                </div>
              )}
            </div>
          </div>
        </div>

        <div className="lg:col-span-2 rounded-lg border border-slate-800 bg-slate-900/60 p-4 space-y-3">
          <div className="flex items-center justify-between">
            <div className="text-xs uppercase tracking-wide text-slate-500">Entry Detail</div>
            <div className="flex gap-2">
              <button
                onClick={refreshSelected}
                disabled={loading || !selectedId}
                className="px-3 py-1.5 rounded bg-slate-800 border border-slate-700 text-slate-300 text-xs disabled:opacity-40"
              >
                Refresh Selected
              </button>
              <button
                onClick={deleteSelected}
                disabled={loading || !selectedId}
                className="px-3 py-1.5 rounded bg-red-900/30 border border-red-700 text-red-300 text-xs disabled:opacity-40"
              >
                Delete Entry
              </button>
            </div>
          </div>

          {error && (
            <div className="rounded border border-red-800 bg-red-950/40 px-3 py-2 text-xs text-red-300">
              {error}
            </div>
          )}

          {!selected && (
            <div className="text-sm text-slate-600 border border-dashed border-slate-800 rounded p-6 text-center">
              Select an entry to inspect/test.
            </div>
          )}

          {selected && (
            <div className="space-y-4">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
                <div className="border border-slate-800 rounded p-3 bg-slate-950/60">
                  <div className="text-slate-500">Name</div>
                  <div>{selected.name}</div>
                  <div className="text-slate-500 mt-2">State</div>
                  <div>{selected.state}</div>
                  <div className="text-slate-500 mt-2">Runs</div>
                  <div>
                    {selected.runs_count} / {selected.max_iterations}
                  </div>
                </div>
                <div className="border border-slate-800 rounded p-3 bg-slate-950/60">
                  <div className="text-slate-500">Contract Address</div>
                  <div className="break-all">{selected.contract_address || 'not deployed'}</div>
                  <div className="text-slate-500 mt-2">Network</div>
                  <div>{selected.deployed_network || 'n/a'}</div>
                  <div className="text-slate-500 mt-2">Method</div>
                  <div>{selected.deploy_method || 'n/a'}</div>
                </div>
              </div>

              <details className="border border-slate-800 rounded bg-slate-950/60">
                <summary className="cursor-pointer px-3 py-2 text-xs text-slate-300">
                  Prompt / Source / ABI
                </summary>
                <div className="px-3 pb-3 space-y-3">
                  <div>
                    <div className="text-[11px] text-slate-500 mb-1">Prompt</div>
                    <pre className="text-xs whitespace-pre-wrap break-words">{selected.prompt}</pre>
                  </div>
                  <div>
                    <div className="text-[11px] text-slate-500 mb-1">Source</div>
                    <pre className="text-xs whitespace-pre-wrap break-words max-h-56 overflow-auto">
                      {selected.source_code || '// empty'}
                    </pre>
                  </div>
                  <div>
                    <div className="text-[11px] text-slate-500 mb-1">ABI</div>
                    <pre className="text-xs whitespace-pre-wrap break-words max-h-56 overflow-auto">
                      {stringifyResult(selected.abi || [])}
                    </pre>
                  </div>
                </div>
              </details>

              <div className="border border-slate-800 rounded bg-slate-950/60 p-3">
                <div className="text-xs text-slate-400 mb-2">Contract Functions</div>
                {!selected.contract_address && (
                  <div className="text-xs text-yellow-400">
                    This entry has no deployed address yet. Deploy first to run interactions.
                  </div>
                )}
                {functions.length === 0 && (
                  <div className="text-xs text-slate-600">No callable functions found in ABI.</div>
                )}
                <div className="space-y-3">
                  {functions.map((fn) => {
                    const signature = `${fn.name}(${(fn.inputs ?? []).map((input) => input.type).join(',')})`;
                    const output = fnOutputs[signature];
                    const mutability = fn.stateMutability ?? 'nonpayable';
                    const isRead = mutability === 'view' || mutability === 'pure';
                    return (
                      <div key={signature} className="border border-slate-800 rounded p-2 bg-slate-900/50">
                        <div className="flex items-center justify-between">
                          <div className="text-xs text-slate-200">
                            {signature}
                            <span className="ml-2 text-slate-500">[{mutability}]</span>
                          </div>
                          <button
                            onClick={() => runFunction(fn)}
                            disabled={busyFunction === signature || !selected.contract_address}
                            className="px-2 py-1 text-[11px] rounded border border-cyan-600/40 bg-cyan-600/10 text-cyan-300 disabled:opacity-40"
                          >
                            {busyFunction === signature
                              ? 'Running...'
                              : isRead
                                ? 'Read'
                                : 'Sign & Send'}
                          </button>
                        </div>
                        {(fn.inputs ?? []).length > 0 && (
                          <div className="mt-2 grid grid-cols-1 md:grid-cols-2 gap-2">
                            {(fn.inputs ?? []).map((input, idx) => (
                              <input
                                key={`${signature}-${idx}`}
                                value={fnInputs[signature]?.[idx] ?? ''}
                                onChange={(e) => setFnInputValue(signature, idx, e.target.value)}
                                placeholder={`${input.name || `arg${idx}`}: ${input.type}`}
                                className="bg-slate-950 border border-slate-700 rounded px-2 py-1 text-xs focus:outline-none focus:border-violet-600"
                              />
                            ))}
                          </div>
                        )}
                        {output && (
                          <pre className="mt-2 text-[11px] text-green-300 whitespace-pre-wrap break-words bg-black/30 rounded p-2 overflow-auto">
                            {output}
                          </pre>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>
            </div>
          )}
        </div>
      </div>

    </div>
  );
}
