// src/components/Home.tsx
import React, { useRef, useState, useEffect } from 'react';
import { Table, Button, Space, Alert, Tooltip, Select } from 'antd';
import {
  LoadingOutlined,
  CheckCircleOutlined,
  CloseCircleOutlined,
  DeleteOutlined,
} from '@ant-design/icons';
import { useStore } from './context/StoreContext';
import { useDocuments } from './hooks/useDocuments';
import { useDocument } from './hooks/useDocument';
import RAGComponent from './components/RAGComponent';    // ← import your RAG component

const { Option } = Select;

const fileStatusMapping: { [key: number]: string } = {
  0: "Uploading",
  1: "Extracting",
  2: "Processing",
  3: "Processed",
  4: "Failed",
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

  const [mode, setMode] = useState<'Files' | 'RAG'>('Files');
  const [deletingIds, setDeletingIds] = useState<string[]>([]);
  const isConfirmingRef = useRef(false);

  const handleUploadClick = () => {
    fileInputRef.current?.click();
  };

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    if (file.type !== 'application/pdf') {
      alert('Please select a PDF file.');
      return;
    }

    const newDocument = {
      id: Date.now().toString(), // temp ID string
      filename: file.name,
      size_in_kb: Math.round(file.size / 1024),
      date_uploaded: new Date().toISOString(),
      file_status: 0,
    };

    dispatch({
      type: 'SET_DOCUMENTS',
      payload: [...(state.documents ?? []), newDocument]
    });
    uploadDocument(file);
    e.target.value = '';
  };

  const handleDelete = (id: string) => {
    // mark that confirm is about to show
    isConfirmingRef.current = true;
    const confirmed = window.confirm(
      'Are you sure you want to delete this document? This cannot be undone.'
    );
    isConfirmingRef.current = false;

    if (!confirmed) {
      return;
    }
    // mark as deleting
    setDeletingIds(prev => [...prev, id]);
    deleteDocument(id, () => {
      // on success remove from store
      dispatch({
        type: 'SET_DOCUMENTS',
        payload: state.documents
          ? state.documents.filter((doc: any) => doc.id !== id)
          : [],           // <-- guaranteed array
      });
      // clear from deletingIds
      setDeletingIds(prev => prev.filter(x => x !== id));
    });
  };

  // Periodic silent reload every 1 minute, skipping if confirming or deletion in progress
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
        return <span>{icon}{statusText}</span>;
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
          {mode === 'Files' && (<Button type="primary" onClick={handleUploadClick}>
            Upload
          </Button>)}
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
        <input
          type="file"
          accept="application/pdf"
          style={{ display: 'none' }}
          ref={fileInputRef}
          onChange={handleFileChange}
        />
        {mode === 'RAG' ? (
          <RAGComponent />
        ) : (
          <Table
            dataSource={state.documents || []}
            columns={columns}
            rowKey="id"
            locale={{ emptyText: "No files available" }}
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
