// api/documents.ts
import { API_BASE_URL } from '../config';

export interface DocumentType {
  id: string;
  filename: string;
  size_in_kb: number;
  extension: string;
  date_uploaded: string;
  file_status: number;
  upload_instruction?: string;
  file?: string;
}

export const fetchDocuments = async (): Promise<DocumentType[]> => {
  const response = await fetch(`${API_BASE_URL}/documents/`);
  if (!response.ok) {
    throw new Error(`HTTP error! status: ${response.status}`);
  }
  return await response.json();
};

export const uploadDocument = async (
  file: File,
  uploadInstruction = ''
): Promise<DocumentType> => {
  const formData = new FormData();
  formData.append('file', file);
  formData.append('upload_instruction', uploadInstruction);
  
  const response = await fetch(`${API_BASE_URL}/upload-document/`, {
    method: 'POST',
    body: formData,
  });
  if (!response.ok) {
    throw new Error(`HTTP error! status: ${response.status}`);
  }
  return await response.json();
};

export const fetchDocument = async (document_id: string): Promise<DocumentType> => {
  const response = await fetch(`${API_BASE_URL}/document/${document_id}`);
  if (!response.ok) {
    throw new Error(`HTTP error! status: ${response.status}`);
  }
  return await response.json();
};

// DELETE function:
export const deleteDocument = async (document_id: string): Promise<void> => {
  const response = await fetch(`${API_BASE_URL}/document/${document_id}/`, {
    method: 'DELETE',
  });
  if (!response.ok) {
    throw new Error(`Failed to delete document. Status: ${response.status}`);
  }
};
