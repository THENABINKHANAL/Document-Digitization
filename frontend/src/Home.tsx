// src/components/Home.tsx
import React, { useRef, useState, useEffect } from 'react';
import { Table, Button, Space, Alert, Tooltip, Select, message } from 'antd';
import {
  LoadingOutlined,
  CheckCircleOutlined,
  CloseCircleOutlined,
  DeleteOutlined,
} from '@ant-design/icons';
import { useStore } from './context/StoreContext';
import { useDocuments } from './hooks/useDocuments';
import { useDocument } from './hooks/useDocument';
import RAGComponent from './components/RAGComponent';

const { Option } = Select;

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

  const [mode, setMode] = useState<'Files' | 'RAG'>('Files');
  const [deletingIds, setDeletingIds] = useState<string[]>([]);
  const isConfirmingRef = useRef(false);

  const handleUploadClick = () => {
    fileInputRef.current?.click();
  };

  const handleFolderUploadClick = () => {
    folderInputRef.current?.click();
  };

  const addFilesToTableAndUpload = async (files: File[]) => {
    if (!files.length) return;

    const pdfFiles = files.filter((file) => file.type === 'application/pdf');

    if (!pdfFiles.length) {
      message.warning('No PDF files found.');
      return;
    }

    if (pdfFiles.length !== files.length) {
      message.info(`Uploading ${pdfFiles.length} PDF file(s). Non-PDF files were skipped.`);
    }

    const newDocuments = pdfFiles.map((file, index) => ({
      id: `${Date.now()}-${index}-${file.name}`, // temp ID
      filename: file.webkitRelativePath || file.name, // preserve folder path when uploaded from folder
      size_in_kb: Math.round(file.size / 1024),
      date_uploaded: new Date().toISOString(),
      file_status: 0,
    }));

    dispatch({
      type: 'SET_DOCUMENTS',
      payload: [...(state.documents ?? []), ...newDocuments],
    });

    // Upload all PDFs; use Promise.allSettled so one failure doesn't stop the rest
    await Promise.allSettled(
      pdfFiles.map((file) => Promise.resolve(uploadDocument(file)))
    );

    // Refresh from backend so temp rows get replaced by real server records
    loadDocuments(false);
  };

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(e.target.files ?? []);
    await addFilesToTableAndUpload(files);
    e.target.value = '';
  };

  const handleFolderChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(e.target.files ?? []);
    await addFilesToTableAndUpload(files);
    e.target.value = '';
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