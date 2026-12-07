import React from 'react';
import { Link } from 'react-router-dom';
import {
  Bot,
  FileText,
  ShieldCheck,
  Globe,
  FolderKanban,
  History,
  User,
  ArrowRight,
  MessageSquare,
  Upload,
} from 'lucide-react';

const features = [
  {
    icon: FileText,
    title: 'Document knowledge',
    text: 'Upload PDF, TXT, CSV and more. Your chatbot learns from your own files and answers from them.',
  },
  {
    icon: ShieldCheck,
    title: 'Strict RAG answers',
    text: 'Answers come only from your documents. When the documents do not contain an answer, the bot says so.',
  },
  {
    icon: Globe,
    title: 'Website widget',
    text: 'Embed one script on any website and let your visitors chat with your bot right there.',
  },
  {
    icon: FolderKanban,
    title: 'Projects and chatbots',
    text: 'Organise your work into projects. Each project has its own chatbots and its own knowledge.',
  },
  {
    icon: History,
    title: 'Chat history that persists',
    text: 'Conversations are saved, so you can reopen your last chat any time and keep going.',
  },
  {
    icon: User,
    title: 'Profile and settings',
    text: 'Manage your profile and chat defaults, including changing your password.',
  },
];

const steps = [
  {
    icon: Bot,
    number: '1',
    title: 'Create a chatbot',
    text: 'Give your chatbot a name and a short description of what it should help with.',
  },
  {
    icon: Upload,
    number: '2',
    title: 'Upload your documents',
    text: 'Add the PDFs and files your chatbot should answer from.',
  },
  {
    icon: MessageSquare,
    number: '3',
    title: 'Ask questions or embed the widget',
    text: 'Chat in the playground, or put the widget on your website so visitors can ask questions.',
  },
];

const technologies = [
  'Ollama',
  'qwen2.5:7b',
  'bge-m3',
  'PostgreSQL',
  'ChromaDB',
  'FastAPI',
  'React + Vite',
];

export default function Landing() {
  return (
    <div className="min-h-screen bg-[#F7F9FB] text-slate-900">
      {/* Header */}
      <header className="sticky top-0 z-40 bg-white/90 backdrop-blur border-b border-slate-200">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between">
          <Link to="/" className="flex items-center space-x-3">
            <div className="w-9 h-9 rounded-xl bg-teal-600 flex items-center justify-center text-white shadow-sm">
              <Bot className="w-5 h-5" />
            </div>
            <div>
              <span className="font-bold text-slate-900 tracking-tight text-[15px] block leading-tight">
                RAG AI Agent
              </span>
              <span className="text-[11px] font-medium text-teal-600">Self-Hosted AI</span>
            </div>
          </Link>
          <nav className="hidden md:flex items-center space-x-8 text-sm font-medium text-slate-600">
            <a href="#features" className="hover:text-slate-900 transition-colors">
              Features
            </a>
            <a href="#how-it-works" className="hover:text-slate-900 transition-colors">
              How it works
            </a>
            <a href="#technology" className="hover:text-slate-900 transition-colors">
              Technology
            </a>
          </nav>
          <Link
            to="/agents"
            className="inline-flex items-center space-x-2 bg-teal-700 hover:bg-teal-800 text-white font-semibold px-4 py-2 rounded-xl text-sm transition-colors shadow-sm"
          >
            <span>Open Dashboard</span>
            <ArrowRight className="w-4 h-4" />
          </Link>
        </div>
      </header>

      {/* Hero */}
      <section className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 pt-14 pb-12 sm:pt-20 sm:pb-16">
        <div className="grid lg:grid-cols-2 gap-10 lg:gap-14 items-center">
          <div>
            <span className="inline-flex items-center px-3 py-1 rounded-full text-xs font-semibold bg-teal-50 text-teal-700 border border-teal-100">
              Self-hosted AI chatbot platform
            </span>
            <h1 className="text-4xl sm:text-5xl font-bold tracking-tight text-slate-900 mt-5">
              RAG AI Agent
            </h1>
            <p className="text-lg text-slate-600 mt-4 leading-relaxed">
              Turn your documents into a chatbot that answers from your own
              knowledge. No cloud AI, your data stays on your own server.
            </p>
            <div className="flex flex-wrap items-center gap-3 mt-8">
              <Link
                to="/agents"
                className="inline-flex items-center space-x-2 bg-teal-700 hover:bg-teal-800 text-white font-semibold px-5 py-3 rounded-xl text-sm transition-colors shadow-sm"
              >
                <span>Open Dashboard</span>
                <ArrowRight className="w-4 h-4" />
              </Link>
              <a
                href="#how-it-works"
                className="inline-flex items-center bg-white hover:bg-slate-50 text-slate-700 font-semibold px-5 py-3 rounded-xl text-sm border border-slate-200 transition-colors shadow-sm"
              >
                See how it works
              </a>
            </div>
          </div>

          {/* Sample conversation preview */}
          <div className="bg-white rounded-2xl border border-slate-200 shadow-sm p-5 sm:p-6">
            <div className="flex items-center space-x-3 pb-4 border-b border-slate-100">
              <div className="w-9 h-9 rounded-xl bg-teal-600 flex items-center justify-center text-white">
                <Bot className="w-5 h-5" />
              </div>
              <div>
                <p className="font-semibold text-sm text-slate-900 leading-tight">Support Bot</p>
                <p className="text-xs text-slate-500">Answers from your documents</p>
              </div>
            </div>
            <div className="space-y-4 pt-5">
              <div className="flex justify-end">
                <div className="bg-teal-700 text-white text-sm px-4 py-2.5 rounded-2xl rounded-br-md max-w-[85%]">
                  What does our return policy say?
                </div>
              </div>
              <div className="flex justify-start">
                <div className="bg-slate-100 text-slate-800 text-sm px-4 py-2.5 rounded-2xl rounded-bl-md max-w-[85%]">
                  According to your uploaded policy document, returns are
                  accepted within 30 days of delivery.
                </div>
              </div>
              <div className="flex justify-end">
                <div className="bg-teal-700 text-white text-sm px-4 py-2.5 rounded-2xl rounded-br-md max-w-[85%]">
                  What is my name?
                </div>
              </div>
              <div className="flex justify-start">
                <div className="bg-slate-100 text-slate-800 text-sm px-4 py-2.5 rounded-2xl rounded-bl-md max-w-[85%]">
                  Your name is Ghulam Qadir, as listed in your uploaded CV.
                </div>
              </div>
            </div>
            <p className="text-xs text-slate-400 mt-5">Sample conversation</p>
          </div>
        </div>
      </section>

      {/* Features */}
      <section id="features" className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-14 sm:py-20">
        <div className="text-center max-w-2xl mx-auto">
          <h2 className="text-2xl sm:text-3xl font-bold tracking-tight text-slate-900">
            Everything you need to run your own AI chatbot
          </h2>
          <p className="text-slate-600 mt-3">
            Create chatbots, teach them with your documents, and let people ask
            questions in plain language.
          </p>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-5 mt-10">
          {features.map((feature) => {
            const Icon = feature.icon;
            return (
              <div
                key={feature.title}
                className="bg-white rounded-2xl border border-slate-200 p-6 shadow-sm"
              >
                <div className="w-11 h-11 rounded-xl bg-teal-50 text-teal-700 flex items-center justify-center">
                  <Icon className="w-5 h-5" />
                </div>
                <h3 className="font-semibold text-slate-900 mt-4">{feature.title}</h3>
                <p className="text-sm text-slate-600 mt-1.5 leading-relaxed">{feature.text}</p>
              </div>
            );
          })}
        </div>
      </section>

      {/* How it works */}
      <section id="how-it-works" className="bg-white border-y border-slate-200">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-14 sm:py-20">
          <div className="text-center max-w-2xl mx-auto">
            <h2 className="text-2xl sm:text-3xl font-bold tracking-tight text-slate-900">
              How it works
            </h2>
            <p className="text-slate-600 mt-3">
              Three simple steps, and your chatbot is ready to answer questions.
            </p>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-5 mt-10">
            {steps.map((step) => {
              const Icon = step.icon;
              return (
                <div
                  key={step.number}
                  className="bg-[#F7F9FB] rounded-2xl border border-slate-200 p-6"
                >
                  <div className="flex items-center justify-between">
                    <div className="w-11 h-11 rounded-xl bg-teal-50 text-teal-700 flex items-center justify-center">
                      <Icon className="w-5 h-5" />
                    </div>
                    <span className="w-9 h-9 rounded-full bg-teal-700 text-white font-bold text-sm flex items-center justify-center">
                      {step.number}
                    </span>
                  </div>
                  <p className="text-xs font-semibold text-teal-700 uppercase tracking-wide mt-5">
                    Step {step.number}
                  </p>
                  <h3 className="font-semibold text-slate-900 mt-1">{step.title}</h3>
                  <p className="text-sm text-slate-600 mt-1.5 leading-relaxed">{step.text}</p>
                </div>
              );
            })}
          </div>
        </div>
      </section>

      {/* Technology */}
      <section id="technology" className="bg-[#0F2A3D] text-white">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-14 sm:py-20">
          <div className="max-w-2xl">
            <h2 className="text-2xl sm:text-3xl font-bold tracking-tight text-white">
              Built on your own server
            </h2>
            <p className="text-white/70 mt-3 leading-relaxed">
              Self-hosted with Ollama. No cloud AI service, your data stays on
              your own server.
            </p>
          </div>
          <div className="flex flex-wrap gap-2.5 mt-8">
            {technologies.map((tech) => (
              <span
                key={tech}
                className="px-4 py-1.5 rounded-full bg-white/10 border border-white/15 text-sm font-medium text-white/90"
              >
                {tech}
              </span>
            ))}
          </div>
        </div>
      </section>

      {/* Footer */}
      <footer className="bg-white border-t border-slate-200">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
          <div className="flex items-center space-x-3">
            <div className="w-9 h-9 rounded-xl bg-teal-600 flex items-center justify-center text-white shadow-sm">
              <Bot className="w-5 h-5" />
            </div>
            <div>
              <p className="font-bold text-slate-900 tracking-tight text-[15px] leading-tight">
                RAG AI Agent
              </p>
              <p className="text-xs text-slate-500">
                A self-hosted chatbot platform that answers from your documents.
              </p>
            </div>
          </div>
          <div className="flex flex-col sm:flex-row sm:items-center gap-2 sm:gap-6">
            <p className="text-sm text-slate-500">Self-hosted on your own server.</p>
            <Link to="/agents" className="text-sm font-semibold text-teal-700 hover:text-teal-800">
              Open Dashboard
            </Link>
          </div>
        </div>
      </footer>
    </div>
  );
}
