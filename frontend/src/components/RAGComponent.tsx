// src/components/RAGComponent.tsx
import React, { useState } from 'react';
import { Input, Button, Typography, List, Image, Modal, Space } from 'antd';
import { SearchOutlined } from '@ant-design/icons';
import { fetchSectionEmbeddings, SectionMatch } from '../api/sectionEmbeddings';
import "./RAGComponent.css";
import {IMAGE_BASE_URL} from '../config.ts'

const { Title } = Typography;
const { TextArea } = Input;

interface Source {
  url: string;
  accuracy: number; // percentage
  content: string;   // HTML content
  bbox: { top: number; left: number; width: number; height: number };
}

const RAGComponent: React.FC = () => {
  const [query, setQuery] = useState('');
  const [answer, setAnswer] = useState<string | null>(null);
  const [sources, setSources] = useState<Source[]>([]);
  const [previewVisible, setPreviewVisible] = useState(false);
  const [previewItem, setPreviewItem] = useState<Source | null>(null);

  // ← NEW: loading state
  const [loading, setLoading] = useState(false);

  const handleSubmit = async () => {
    setLoading(true);                 // ← start spinner & disable
    try {
      const { matches, answer } = await fetchSectionEmbeddings(query);
      setAnswer(answer);
      const mapped: Source[] = matches.map((m: SectionMatch) => ({
        url: `${IMAGE_BASE_URL}/media/images/${m.image_id}.png`,
        accuracy: Math.round((m.score || 0) * 100),
        content: m.content || '',
        bbox: m.bbox,
      }));
      setSources(mapped);
    } catch (err) {
      console.error('RAG fetch failed', err);
      setAnswer('Failed to fetch answer.');
      setSources([]);
    } finally {
      setLoading(false);              // ← stop spinner & re-enable
    }
  };

  const openPreview = (source: Source) => {
    setPreviewItem(source);
    setPreviewVisible(true);
  };

  const closePreview = () => {
    setPreviewVisible(false);
    setPreviewItem(null);
  };

  return (
    <div style={{ padding: '1rem' }} className="ragContainer">
      <Space direction="vertical" style={{ width: '100%' }} size="large">
        <Title level={4}>Ask a question</Title>
        <TextArea
          rows={3}
          placeholder="Type your question here..."
          value={query}
          onChange={e => setQuery(e.target.value)}
        />

        {/* ← UPDATED: loading & disabled props */}
        <Button
          type="primary"
          icon={<SearchOutlined />}
          onClick={handleSubmit}
          loading={loading}
          disabled={!query.trim() || loading}
        >
          Submit
        </Button>

        {answer && (
          <div>
            <Title level={5}>Answer</Title>
            <div dangerouslySetInnerHTML={{ __html: answer }} />
          </div>
        )}

        {sources.length > 0 && (
          <div>
            <Title level={5}>Sources</Title>
            <List
              itemLayout="horizontal"
              dataSource={sources}
              renderItem={source => (
                <List.Item onClick={() => openPreview(source)}>
                  <div style={{display: 'flex', width: '100%'}}>
                    <div style={{display: 'flex', flexDirection: 'column', flex: "1"}}>
                      <div style={{flex: 1, overflow: 'auto'}}  dangerouslySetInnerHTML={{ __html: source.content }}></div>
                        <div style={{ marginTop: '0.5rem', marginLeft: '0.5rem', textAlign: 'right'  }}>
                          Accuracy: {source.accuracy}%
                        </div>
                    </div>
                  
                  <div style={{ display:'flex', justifyContent:'center', alignItems:'center', marginLeft: '5px'}}>
                  <Image
                    src={source.url}
                    width={120}
                    style={{ objectFit: 'cover', maxHeight: '150px' }}
                    preview={false}
                  />
                  </div>
                </div>
                </List.Item>
              )}
            />
          </div>
        )}

        <Modal
          visible={previewVisible}
          footer={null}
          onCancel={closePreview}
          width={1200}
        >
          {previewItem && (
            <div style={{ display: 'flex', gap: '1rem', padding: '40px 20px' }}>
              <div style={{ flex: 1, maxHeight: '80vh', overflowY: 'auto' }}>
                <div dangerouslySetInnerHTML={{ __html: previewItem.content }} />
                <div style={{ marginTop: '1rem' }}>
                  Accuracy: {previewItem.accuracy}%
                </div>
              </div>
              <div style={{ flex: 1, textAlign: 'center' }}>
                <div style={{position:'relative', width: 'fit-content', margin: '0px auto'}}>
                <Image
                  src={previewItem.url}
                  style={{ maxHeight: '80vh', objectFit: 'contain' }}
                  preview={false}
                />
                {previewItem.bbox && (
                  <div
                    style={{
                      position: 'absolute',
                      top: `${previewItem.bbox.top*100}%`,
                      left: `${previewItem.bbox.left*100}%`,
                      width: `${previewItem.bbox.width*100}%`,
                      height: `${previewItem.bbox.height*100}%`,
                      border: '2px solid rgba(0, 4, 255, 0.9)',
                      background: 'rgba(22, 108, 236, 0.1)',
                      boxSizing: 'border-box',
                    }}
                  />
                )}
              </div>
              </div>
            </div>
          )}
        </Modal>
      </Space>
    </div>
  );
};

export default RAGComponent;
