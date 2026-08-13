// src/components/Home.tsx
import React, { useRef, useState, useEffect } from 'react';
import {
  Table,
  Button,
  Space,
  Alert,
  Tooltip,
  Select,
  message,
  Modal,
  Checkbox,
  Card,
  Typography,
  Empty,
  Input,
  Tag,
} from 'antd';
import {
  LoadingOutlined,
  CheckCircleOutlined,
  CloseCircleOutlined,
  DeleteOutlined,
  AudioOutlined,
  StopOutlined,
} from '@ant-design/icons';
import { useStore } from './context/StoreContext';
import { useDocuments } from './hooks/useDocuments';
import { useDocument } from './hooks/useDocument';
import RAGComponent from './components/RAGComponent';
import { fetchTranscribeSession } from './api/transcription';

const { Option } = Select;
const { Text } = Typography;
const { TextArea } = Input;

interface PendingUploadFile {
  id: string;
  file: File;
  previewUrl: string;
  selected: boolean;
}

type DictationState = 'idle' | 'connecting' | 'recording' | 'error';

interface TranscriptResultPayload {
  Transcript?: {
    Results?: Array<{
      IsPartial?: boolean;
      Alternatives?: Array<{
        Transcript?: string;
      }>;
    }>;
  };
}

const fileStatusMapping: { [key: number]: string } = {
  0: 'Uploading',
  1: 'Extracting',
  2: 'Processing',
  3: 'Processed',
  4: 'Failed',
};

const formatFileSize = (sizeInKB: number): string => {
  if (sizeInKB < 1024) {
    return `${sizeInKB} KB`;
  } else if (sizeInKB < 1024 * 1024) {
    return `${(sizeInKB / 1024).toFixed(2)} MB`;
  } else {
    return `${(sizeInKB / (1024 * 1024)).toFixed(2)} GB`;
  }
};

const Home: React.FC = () => {
  const { state, dispatch } = useStore();
  const { loading, error, handleUpload: uploadDocument, loadDocuments } = useDocuments();
  const { deleteDocument } = useDocument();

  const fileInputRef = useRef<HTMLInputElement>(null);
  const folderInputRef = useRef<HTMLInputElement>(null);
  const pendingUploadFilesRef = useRef<PendingUploadFile[]>([]);

  const [mode, setMode] = useState<'Files' | 'RAG'>('Files');
  const [deletingIds, setDeletingIds] = useState<string[]>([]);
  const [pendingUploadFiles, setPendingUploadFiles] = useState<PendingUploadFile[]>([]);
  const [isUploadModalOpen, setIsUploadModalOpen] = useState(false);
  const [isSubmittingUploads, setIsSubmittingUploads] = useState(false);
  const [uploadInstruction, setUploadInstruction] = useState('');
  const [liveTranscript, setLiveTranscript] = useState('');
  const [dictationState, setDictationState] = useState<DictationState>('idle');
  const [dictationError, setDictationError] = useState<string | null>(null);
  const isConfirmingRef = useRef(false);
  const transcriptionSocketRef = useRef<WebSocket | null>(null);
  const audioContextRef = useRef<AudioContext | null>(null);
  const microphoneStreamRef = useRef<MediaStream | null>(null);
  const sourceNodeRef = useRef<MediaStreamAudioSourceNode | null>(null);
  const processorNodeRef = useRef<ScriptProcessorNode | null>(null);

  const handleUploadClick = () => {
    fileInputRef.current?.click();
  };

  const handleFolderUploadClick = () => {
    folderInputRef.current?.click();
  };

  const clearPendingUploadFiles = (filesToClear: PendingUploadFile[] = pendingUploadFiles) => {
    filesToClear.forEach((file) => URL.revokeObjectURL(file.previewUrl));
    setPendingUploadFiles([]);
    setUploadInstruction('');
    setLiveTranscript('');
    setDictationError(null);
  };

  const addFilesToSelection = (files: File[]) => {
    if (!files.length) return;

    const pdfFiles = files.filter((file) => file.type === 'application/pdf');

    if (!pdfFiles.length) {
      message.warning('No PDF files found.');
      return;
    }

    if (pdfFiles.length !== files.length) {
      message.info(`Added ${pdfFiles.length} PDF file(s). Non-PDF files were skipped.`);
    }

    setPendingUploadFiles((prev) => {
      const next = [...prev];

      pdfFiles.forEach((file, index) => {
        const identity = `${file.name}::${file.size}::${file.lastModified}::${file.webkitRelativePath}`;
        const alreadySelected = next.some(
          (item) =>
            `${item.file.name}::${item.file.size}::${item.file.lastModified}::${item.file.webkitRelativePath}` ===
            identity
        );

        if (!alreadySelected) {
          next.push({
            id: `${Date.now()}-${index}-${file.name}`,
            file,
            previewUrl: URL.createObjectURL(file),
            selected: true,
          });
        }
      });

      if (!next.length) {
        return prev;
      }

      return next;
    });

    setIsUploadModalOpen(true);
  };

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(e.target.files ?? []);
    addFilesToSelection(files);
    e.target.value = '';
  };

  const handleFolderChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(e.target.files ?? []);
    addFilesToSelection(files);
    e.target.value = '';
  };

  const handlePendingFileToggle = (id: string, selected: boolean) => {
    setPendingUploadFiles((prev) =>
      prev.map((file) => (file.id === id ? { ...file, selected } : file))
    );
  };

  const handleToggleAllPendingFiles = (selected: boolean) => {
    setPendingUploadFiles((prev) => prev.map((file) => ({ ...file, selected })));
  };

  const handleRemovePendingFile = (id: string) => {
    setPendingUploadFiles((prev) => {
      const fileToRemove = prev.find((file) => file.id === id);
      if (fileToRemove) {
        URL.revokeObjectURL(fileToRemove.previewUrl);
      }

      const next = prev.filter((file) => file.id !== id);
      if (!next.length) {
        setIsUploadModalOpen(false);
      }
      return next;
    });
  };

  const handleUploadSelectedFiles = async () => {
    const selectedFiles = pendingUploadFiles.filter((file) => file.selected);

    if (!selectedFiles.length) {
      message.warning('Select at least one PDF to upload.');
      return;
    }

    const newDocuments = selectedFiles.map((entry, index) => ({
      id: `${Date.now()}-${index}-${entry.file.name}`,
      filename: entry.file.webkitRelativePath || entry.file.name,
      size_in_kb: Math.round(entry.file.size / 1024),
      date_uploaded: new Date().toISOString(),
      file_status: 0,
      upload_instruction: uploadInstruction,
    }));

    dispatch({
      type: 'SET_DOCUMENTS',
      payload: [...(state.documents ?? []), ...newDocuments],
    });

    setIsSubmittingUploads(true);

    try {
      await Promise.allSettled(
        selectedFiles.map((entry) =>
          Promise.resolve(uploadDocument(entry.file, uploadInstruction.trim()))
        )
      );
      stopDictation();
      clearPendingUploadFiles();
      setIsUploadModalOpen(false);
      loadDocuments(false);
    } finally {
      setIsSubmittingUploads(false);
    }
  };

  const selectedPendingCount = pendingUploadFiles.filter((file) => file.selected).length;
  const allPendingSelected =
    pendingUploadFiles.length > 0 && selectedPendingCount === pendingUploadFiles.length;

  useEffect(() => {
    pendingUploadFilesRef.current = pendingUploadFiles;
  }, [pendingUploadFiles]);

  useEffect(() => {
    return () => {
      const socket = transcriptionSocketRef.current;
      if (socket && socket.readyState === WebSocket.OPEN) {
        socket.close();
      }
      cleanupAudioResources();
      transcriptionSocketRef.current = null;
      pendingUploadFilesRef.current.forEach((file) => URL.revokeObjectURL(file.previewUrl));
    };
  }, []);

  const appendInstructionText = (text: string) => {
    const normalized = text.trim();
    if (!normalized) {
      return;
    }

    setUploadInstruction((prev) => {
      const prefix = prev.trim().length ? `${prev.trimEnd()} ` : '';
      return `${prefix}${normalized}`.trim();
    });
  };

  const crcTable = (() => {
    const table = new Uint32Array(256);
    for (let i = 0; i < 256; i += 1) {
      let c = i;
      for (let j = 0; j < 8; j += 1) {
        c = (c & 1) !== 0 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
      }
      table[i] = c >>> 0;
    }
    return table;
  })();

  const crc32 = (buffer: Uint8Array) => {
    let crc = 0xffffffff;
    for (let i = 0; i < buffer.length; i += 1) {
      crc = crcTable[(crc ^ buffer[i]) & 0xff] ^ (crc >>> 8);
    }
    return (crc ^ 0xffffffff) >>> 0;
  };

  const floatTo16BitPCM = (input: Float32Array) => {
    const pcmBuffer = new ArrayBuffer(input.length * 2);
    const view = new DataView(pcmBuffer);

    for (let i = 0; i < input.length; i += 1) {
      const sample = Math.max(-1, Math.min(1, input[i]));
      view.setInt16(i * 2, sample < 0 ? sample * 0x8000 : sample * 0x7fff, true);
    }

    return new Uint8Array(pcmBuffer);
  };

  const downsampleBuffer = (
    buffer: Float32Array,
    inputSampleRate: number,
    outputSampleRate: number
  ) => {
    if (outputSampleRate >= inputSampleRate) {
      return buffer;
    }

    const sampleRateRatio = inputSampleRate / outputSampleRate;
    const newLength = Math.round(buffer.length / sampleRateRatio);
    const result = new Float32Array(newLength);
    let offsetResult = 0;
    let offsetBuffer = 0;

    while (offsetResult < result.length) {
      const nextOffsetBuffer = Math.round((offsetResult + 1) * sampleRateRatio);
      let accum = 0;
      let count = 0;

      for (let i = offsetBuffer; i < nextOffsetBuffer && i < buffer.length; i += 1) {
        accum += buffer[i];
        count += 1;
      }

      result[offsetResult] = count > 0 ? accum / count : 0;
      offsetResult += 1;
      offsetBuffer = nextOffsetBuffer;
    }

    return result;
  };

  const encodeEventStreamMessage = (headers: Record<string, string>, payload: Uint8Array) => {
    const encoder = new TextEncoder();
    const headerChunks: Uint8Array[] = [];

    Object.entries(headers).forEach(([name, value]) => {
      const nameBytes = encoder.encode(name);
      const valueBytes = encoder.encode(value);
      const header = new Uint8Array(1 + nameBytes.length + 1 + 2 + valueBytes.length);
      let offset = 0;
      header[offset] = nameBytes.length;
      offset += 1;
      header.set(nameBytes, offset);
      offset += nameBytes.length;
      header[offset] = 7;
      offset += 1;
      header[offset] = (valueBytes.length >> 8) & 0xff;
      header[offset + 1] = valueBytes.length & 0xff;
      offset += 2;
      header.set(valueBytes, offset);
      headerChunks.push(header);
    });

    const headersLength = headerChunks.reduce((sum, chunk) => sum + chunk.length, 0);
    const totalLength = 4 + 4 + 4 + headersLength + payload.length + 4;
    const message = new Uint8Array(totalLength);
    const view = new DataView(message.buffer);

    view.setUint32(0, totalLength, false);
    view.setUint32(4, headersLength, false);
    view.setUint32(8, crc32(message.subarray(0, 8)), false);

    let offset = 12;
    headerChunks.forEach((chunk) => {
      message.set(chunk, offset);
      offset += chunk.length;
    });

    message.set(payload, offset);
    offset += payload.length;

    view.setUint32(offset, crc32(message.subarray(0, offset)), false);
    return message.buffer;
  };

  const decodeEventStreamMessage = async (eventData: Blob | ArrayBuffer | string) => {
    if (typeof eventData === 'string') {
      return eventData;
    }

    const arrayBuffer =
      eventData instanceof Blob ? await eventData.arrayBuffer() : eventData;
    const bytes = new Uint8Array(arrayBuffer);
    if (bytes.length < 16) {
      return '';
    }

    const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    const headersLength = view.getUint32(4, false);
    const payloadStart = 12 + headersLength;
    const payloadEnd = bytes.length - 4;
    if (payloadEnd <= payloadStart) {
      return '';
    }

    return new TextDecoder().decode(bytes.subarray(payloadStart, payloadEnd));
  };

  const processTranscriptPayload = (payloadText: string) => {
    if (!payloadText) {
      return;
    }

    let payload: TranscriptResultPayload;
    try {
      payload = JSON.parse(payloadText) as TranscriptResultPayload;
    } catch {
      return;
    }

    const results = payload.Transcript?.Results ?? [];
    let partialTranscript = '';

    results.forEach((result) => {
      const transcript = result.Alternatives?.[0]?.Transcript?.trim() ?? '';
      if (!transcript) {
        return;
      }

      if (result.IsPartial) {
        partialTranscript = transcript;
      } else {
        appendInstructionText(transcript);
      }
    });

    setLiveTranscript(partialTranscript);
  };

  const cleanupAudioResources = () => {
    processorNodeRef.current?.disconnect();
    sourceNodeRef.current?.disconnect();
    microphoneStreamRef.current?.getTracks().forEach((track) => track.stop());
    audioContextRef.current?.close();
    processorNodeRef.current = null;
    sourceNodeRef.current = null;
    microphoneStreamRef.current = null;
    audioContextRef.current = null;
  };

  const stopDictation = async (isUnmounting = false) => {
    const socket = transcriptionSocketRef.current;
    if (socket && socket.readyState === WebSocket.OPEN) {
      socket.send(
        encodeEventStreamMessage(
          {
            ':content-type': 'application/octet-stream',
            ':event-type': 'AudioEvent',
            ':message-type': 'event',
          },
          new Uint8Array()
        )
      );
    }

    cleanupAudioResources();

    if (socket) {
      socket.close();
    }

    transcriptionSocketRef.current = null;
    setLiveTranscript('');
    if (!isUnmounting) {
      setDictationState('idle');
    }
  };

  const startDictation = async () => {
    if (dictationState === 'connecting' || dictationState === 'recording') {
      return;
    }

    setDictationError(null);
    setLiveTranscript('');
    setDictationState('connecting');

    try {
      const session = await fetchTranscribeSession();
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });

      const socket = new WebSocket(session.url);
      socket.binaryType = 'arraybuffer';
      transcriptionSocketRef.current = socket;
      microphoneStreamRef.current = stream;

      socket.onopen = async () => {
        const audioContext = new AudioContext();
        audioContextRef.current = audioContext;

        const source = audioContext.createMediaStreamSource(stream);
        sourceNodeRef.current = source;

        const processor = audioContext.createScriptProcessor(4096, 1, 1);
        processorNodeRef.current = processor;

        processor.onaudioprocess = (audioEvent) => {
          if (socket.readyState !== WebSocket.OPEN) {
            return;
          }

          const inputData = audioEvent.inputBuffer.getChannelData(0);
          const downsampledData = downsampleBuffer(
            inputData,
            audioContext.sampleRate,
            session.sampleRate
          );
          const pcmData = floatTo16BitPCM(downsampledData);
          socket.send(
            encodeEventStreamMessage(
              {
                ':content-type': 'application/octet-stream',
                ':event-type': 'AudioEvent',
                ':message-type': 'event',
              },
              pcmData
            )
          );
        };

        source.connect(processor);
        processor.connect(audioContext.destination);
        setDictationState('recording');
      };

      socket.onmessage = async (event) => {
        const payloadText = await decodeEventStreamMessage(event.data);
        processTranscriptPayload(payloadText);
      };

      socket.onerror = () => {
        setDictationError('Voice input failed while streaming to AWS Transcribe.');
        setDictationState('error');
      };

      socket.onclose = () => {
        cleanupAudioResources();
        transcriptionSocketRef.current = null;
        setLiveTranscript('');
        setDictationState((prev) => (prev === 'error' ? 'error' : 'idle'));
      };
    } catch (error) {
      await stopDictation();
      setDictationState('error');
      setDictationError(
        error instanceof Error ? error.message : 'Unable to start AWS voice input.'
      );
    }
  };

  const handleDelete = (id: string) => {
    isConfirmingRef.current = true;
    const confirmed = window.confirm(
      'Are you sure you want to delete this document? This cannot be undone.'
    );
    isConfirmingRef.current = false;

    if (!confirmed) {
      return;
    }

    setDeletingIds((prev) => [...prev, id]);

    deleteDocument(id, () => {
      dispatch({
        type: 'SET_DOCUMENTS',
        payload: state.documents
          ? state.documents.filter((doc: any) => doc.id !== id)
          : [],
      });

      setDeletingIds((prev) => prev.filter((x) => x !== id));
    });
  };

  useEffect(() => {
    const intervalId = setInterval(() => {
      if (isConfirmingRef.current || deletingIds.length > 0) {
        return;
      }
      loadDocuments(false);
    }, 60 * 1000);

    return () => {
      clearInterval(intervalId);
    };
  }, [loadDocuments, deletingIds]);

  const columns = [
    {
      title: 'Filename',
      dataIndex: 'filename',
      key: 'filename',
      render: (text: string, record: any) => {
        const statusText =
          typeof record.file_status === 'number'
            ? fileStatusMapping[record.file_status]
            : record.file_status;

        if (statusText === 'Processed') {
          return <a href={`/document/${record.id}`}>{text}</a>;
        }
        return text;
      },
    },
    {
      title: 'Size',
      dataIndex: 'size_in_kb',
      key: 'size_in_kb',
      render: (size: number) => formatFileSize(size),
    },
    {
      title: 'Date Uploaded',
      dataIndex: 'date_uploaded',
      key: 'date_uploaded',
      render: (date: string) => new Date(date).toLocaleString(),
    },
    {
      title: 'Status',
      dataIndex: 'file_status',
      key: 'file_status',
      render: (status: number) => {
        const statusText =
          typeof status === 'number' ? fileStatusMapping[status] : status;

        let icon = null;
        if (status <= 2) {
          icon = <LoadingOutlined style={{ marginRight: 8 }} />;
        } else if (status === 3) {
          icon = <CheckCircleOutlined style={{ marginRight: 8 }} />;
        } else if (status === 4) {
          icon = <CloseCircleOutlined style={{ marginRight: 8 }} />;
        }

        return (
          <span>
            {icon}
            {statusText}
          </span>
        );
      },
    },
    {
      title: 'Actions',
      key: 'actions',
      render: (_: any, record: any) => (
        <Tooltip title="Delete">
          <Button
            danger
            onClick={() => handleDelete(record.id)}
            disabled={deletingIds.includes(record.id)}
            icon={<DeleteOutlined />}
            shape="round"
          />
        </Tooltip>
      ),
    },
  ];

  return (
    <div style={{ minWidth: '100vw', minHeight: '100vh', alignItems: 'baseline' }}>
      <div style={{ padding: '2rem', maxWidth: '1200px', margin: '0 auto' }}>
        <Space style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '1rem' }}>
          <Select value={mode} onChange={setMode} style={{ width: 120 }}>
            <Option value="Files">Files</Option>
            <Option value="RAG">RAG</Option>
          </Select>

          <h3 style={{marginBottom: '0px'}}></h3>

          {mode === 'Files' && (
            <Space>
              <Button type="primary" onClick={handleUploadClick}>
                Upload PDFs
              </Button>
              <Button onClick={handleFolderUploadClick}>
                Upload Folder
              </Button>
            </Space>
          )}
        </Space>

        {error && (
          <Alert
            message="Error"
            description={`Error loading files: ${error}`}
            type="error"
            showIcon
            style={{ marginBottom: '1rem' }}
          />
        )}

        {/* Multi-PDF picker */}
        <input
          type="file"
          accept="application/pdf"
          multiple
          style={{ display: 'none' }}
          ref={fileInputRef}
          onChange={handleFileChange}
        />

        {/* Folder picker (recursive in supported browsers like Chrome/Edge) */}
        <input
          type="file"
          multiple
          style={{ display: 'none' }}
          ref={folderInputRef}
          onChange={handleFolderChange}
          {...({ webkitdirectory: '', directory: '' } as any)}
        />

        <Modal
          title="Review PDFs Before Upload"
          open={isUploadModalOpen}
          onCancel={() => {
            if (isSubmittingUploads) {
              return;
            }
            stopDictation();
            clearPendingUploadFiles();
            setIsUploadModalOpen(false);
          }}
          width={1100}
          destroyOnHidden
          footer={[
            <Button
              key="cancel"
              onClick={() => {
                stopDictation();
                clearPendingUploadFiles();
                setIsUploadModalOpen(false);
              }}
              disabled={isSubmittingUploads}
            >
              Cancel
            </Button>,
            <Button
              key="upload"
              type="primary"
              onClick={handleUploadSelectedFiles}
              loading={isSubmittingUploads}
              disabled={!selectedPendingCount}
            >
              Upload Selected ({selectedPendingCount})
            </Button>,
          ]}
        >
          <Card
            size="small"
            styles={{ body: { padding: '1rem' } }}
            style={{ marginBottom: '1rem', borderRadius: 16 }}
          >
            <Space
              direction="vertical"
              size="middle"
              style={{ width: '100%' }}
            >
              <div>
                <Text strong>Upload Instruction</Text>
                <div>
                  <Text type="secondary">
                    Add guidance once and apply it to every selected PDF in this batch.
                  </Text>
                </div>
              </div>

              <TextArea
                value={uploadInstruction}
                onChange={(e) => setUploadInstruction(e.target.value)}
                placeholder="Write the instruction for these PDFs. You can also dictate it with the microphone."
                autoSize={{ minRows: 4, maxRows: 8 }}
              />

              <Space wrap>
                <Button
                  type={dictationState === 'recording' ? 'default' : 'primary'}
                  icon={<AudioOutlined />}
                  onClick={startDictation}
                  loading={dictationState === 'connecting'}
                  disabled={dictationState === 'recording' || !isUploadModalOpen}
                >
                  {dictationState === 'recording' ? 'Listening' : 'Start Voice Input'}
                </Button>
                <Button
                  icon={<StopOutlined />}
                  onClick={() => void stopDictation()}
                  disabled={
                    dictationState !== 'recording' &&
                    dictationState !== 'connecting' &&
                    dictationState !== 'error'
                  }
                >
                  Stop
                </Button>
                <Tag color={dictationState === 'recording' ? 'green' : dictationState === 'error' ? 'red' : 'default'}>
                  {dictationState === 'recording'
                    ? 'Mic active'
                    : dictationState === 'connecting'
                      ? 'Connecting'
                      : dictationState === 'error'
                        ? 'Voice error'
                        : 'Mic idle'}
                </Tag>
              </Space>

              {liveTranscript ? (
                <Text type="secondary">Live transcript: {liveTranscript}</Text>
              ) : null}

              {dictationError ? (
                <Alert
                  type="error"
                  showIcon
                  message="Voice input unavailable"
                  description={dictationError}
                />
              ) : null}
            </Space>
          </Card>

          <Space
            style={{
              width: '100%',
              justifyContent: 'space-between',
              marginBottom: '1rem',
            }}
          >
            <Checkbox
              checked={allPendingSelected}
              indeterminate={selectedPendingCount > 0 && !allPendingSelected}
              onChange={(e) => handleToggleAllPendingFiles(e.target.checked)}
            >
              Select all PDFs
            </Checkbox>
            <Text type="secondary">
              {pendingUploadFiles.length} PDF{pendingUploadFiles.length === 1 ? '' : 's'} ready
            </Text>
          </Space>

          {!pendingUploadFiles.length ? (
            <Empty description="No PDFs selected" />
          ) : (
            <div
              style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(auto-fill, minmax(250px, 1fr))',
                gap: '1rem',
                maxHeight: '65vh',
                overflowY: 'auto',
                paddingRight: '0.25rem',
              }}
            >
              {pendingUploadFiles.map((entry) => (
                <Card
                  key={entry.id}
                  size="small"
                  styles={{
                    body: {
                      padding: '0.75rem',
                      display: 'flex',
                      flexDirection: 'column',
                      gap: '0.75rem',
                    },
                  }}
                >
                  <Space
                    direction="vertical"
                    size={4}
                    style={{ width: '100%' }}
                  >
                    <Checkbox
                      checked={entry.selected}
                      onChange={(e) => handlePendingFileToggle(entry.id, e.target.checked)}
                    >
                      Select
                    </Checkbox>
                    <Text strong ellipsis={{ tooltip: entry.file.webkitRelativePath || entry.file.name }}>
                      {entry.file.webkitRelativePath || entry.file.name}
                    </Text>
                    <Text type="secondary">{formatFileSize(Math.round(entry.file.size / 1024))}</Text>
                  </Space>

                  <div
                    style={{
                      height: 280,
                      borderRadius: 12,
                      overflow: 'hidden',
                      border: '1px solid rgba(5, 5, 5, 0.08)',
                      background: '#f5f5f5',
                    }}
                  >
                    <iframe
                      src={`${entry.previewUrl}#toolbar=0&navpanes=0&scrollbar=0&page=1&view=FitH`}
                      title={entry.file.name}
                      style={{ width: '100%', height: '100%', border: 0 }}
                    />
                  </div>

                  <Button
                    danger
                    onClick={() => handleRemovePendingFile(entry.id)}
                    disabled={isSubmittingUploads}
                  >
                    Remove
                  </Button>
                </Card>
              ))}
            </div>
          )}
        </Modal>

        {mode === 'RAG' ? (
          <RAGComponent />
        ) : (
          <Table
            dataSource={state.documents || []}
            columns={columns}
            rowKey="id"
            locale={{ emptyText: 'No files available' }}
            loading={loading}
            onRow={(record) => ({
              style: deletingIds.includes((record as any).id) ? { opacity: 0.8 } : {},
            })}
          />
        )}
      </div>
    </div>
  );
};

export default Home;
