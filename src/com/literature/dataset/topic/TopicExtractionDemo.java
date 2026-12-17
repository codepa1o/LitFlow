package com.literature.dataset.topic;

import com.literature.dataset.Paper;

import java.io.File;
import java.nio.file.Files;
import java.nio.file.Paths;
import java.util.*;

/**
 * 主题提取演示类 - 8大主题版（增强年份演化分析）
 */
public class TopicExtractionDemo {
    public static void main(String[] args) {
        // 创建测试数据
        List<Paper> testPapers = createTestPapers();

        // 创建主题提取器
        TopicExtractor extractor = new TopicExtractor(testPapers);
        extractor.setNumTopics(8);
        extractor.setNumIterations(800);
        extractor.setTopWordsPerTopic(10);
        extractor.setWeights(2.0, 1.0, 3.0);

        // 运行主题建模
        System.out.println("=".repeat(80));
        System.out.println("开始8大主题提取...");
        System.out.println("=".repeat(80));

        extractor.runTopicModeling();

        // 输出最终结果
        System.out.println("\n" + "=".repeat(80));
        System.out.println("8大主题提取完成！");
        System.out.println("=".repeat(80));

        // 输出每个主题的详细信息
        Map<Integer, Topic> topics = extractor.getTopicMap();
        System.out.println("\n共生成 " + topics.size() + " 个主题：\n");

        for (Topic topic : topics.values()) {
            System.out.println(TopicNamingEnhancer.generateTopicDescription(topic));
            System.out.println();
        }

        // ========== 主题演化分析 ==========
        System.out.println("\n" + "=".repeat(80));
        System.out.println("8大主题年份演化分析");
        System.out.println("=".repeat(80));

        // 创建主题演化分析器
        TopicEvolution evolution = new TopicEvolution(testPapers, topics);

        // 计算主题强度（归一化，并填充缺失年份）
        evolution.calculateTopicStrength(true, true);

        // 分析演化阶段（3年窗口）
        evolution.analyzeEvolutionStages(3);

        // 生成演化报告
        System.out.println(evolution.generateEvolutionReport());

        // 导出演化数据
        try {
            // 创建输出目录
            Files.createDirectories(Paths.get("data/evolution"));

            // 导出CSV数据（包含所有指标）
            evolution.exportEvolutionData("data/evolution/topic_evolution_complete.csv", true);
            // 导出简化版数据
            evolution.exportEvolutionData("data/evolution/topic_evolution.csv", false);
            // 导出演化阶段
            evolution.exportEvolutionStages("data/evolution/evolution_stages.csv");

            // 创建可视化
            TopicEvolutionVisualizer visualizer = new TopicEvolutionVisualizer(evolution, topics);

            // 生成各种图表
            System.out.println("\n📊 正在生成可视化图表...");

            visualizer.generateLineChartHTML("data/evolution/line_chart_8topics.html");
            System.out.println("  ✅ 折线图生成完成");

            System.out.println("\n✅ 8大主题演化分析完成，折线图已保存到 data/evolution/ 目录");

        } catch (Exception e) {
            System.err.println("生成演化图表失败: " + e.getMessage());
            e.printStackTrace();
        }

        // 输出论文分配情况
        System.out.println("\n" + "=".repeat(80));
        System.out.println("8大主题论文分配：");
        System.out.println("=".repeat(80));

        // 统计各主题论文数量
        Map<Integer, Integer> topicCount = new HashMap<>();
        for (Paper paper : extractor.getPapersWithTopics()) {
            Integer topicId = paper.getTopicId();
            topicCount.put(topicId, topicCount.getOrDefault(topicId, 0) + 1);
        }

        for (Map.Entry<Integer, Integer> entry : topicCount.entrySet()) {
            Topic topic = topics.get(entry.getKey());
            System.out.printf("主题%d: %s - %d篇论文\n",
                    entry.getKey(),
                    topic != null ? topic.getName() : "未知主题",
                    entry.getValue());
        }

        // 按年份统计各主题论文数
        System.out.println("\n📅 各主题论文年份分布：");
        Map<Integer, Map<Integer, Integer>> yearTopicCount = new TreeMap<>();

        for (Paper paper : extractor.getPapersWithTopics()) {
            int year = paper.getYear() != null ? paper.getYear() : 2020;
            int topicId = paper.getTopicId();

            yearTopicCount.computeIfAbsent(year, k -> new HashMap<>())
                    .put(topicId, yearTopicCount.get(year).getOrDefault(topicId, 0) + 1);
        }

        // 打印年份分布表头
        System.out.print("年份\t");
        for (int i = 0; i < topics.size(); i++) {
            System.out.print("主题" + i + "\t");
        }
        System.out.println();

        // 打印数据
        for (Map.Entry<Integer, Map<Integer, Integer>> yearEntry : yearTopicCount.entrySet()) {
            System.out.print(yearEntry.getKey() + "\t");
            for (int i = 0; i < topics.size(); i++) {
                System.out.print(yearEntry.getValue().getOrDefault(i, 0) + "\t");
            }
            System.out.println();
        }

        System.out.println("\n📁 图表保存位置：");
        System.out.println("   " + new File("data/evolution").getAbsolutePath());
        System.out.println("\n请打开以下文件查看8大主题演化：");
        System.out.println("   data/evolution/line_chart_8topics.html");
        System.out.println("   data/evolution/stacked_area_8topics.html");
    }

    /**
     * 创建测试论文数据 - 8大主题各3篇，年份分布更广
     */
    private static List<Paper> createTestPapers() {
        List<Paper> papers = new ArrayList<>();

        // 主题1: 深度学习与神经网络
        String[][] topic1Papers = {
                {
                        "基于深度卷积神经网络的图像分类算法研究",
                        "本文提出了一种基于深度卷积神经网络的图像分类算法，在ImageNet数据集上取得了优异的效果。",
                        "深度学习,卷积神经网络,图像分类,注意力机制,ResNet",
                        "2018"
                },
                {
                        "Transformer在计算机视觉中的应用综述",
                        "Transformer架构最初用于自然语言处理，近年来被广泛应用于计算机视觉任务。",
                        "Transformer,Vision Transformer,ViT,计算机视觉,自注意力",
                        "2020"
                },
                {
                        "生成对抗网络研究进展",
                        "生成对抗网络(GAN)由生成器和判别器组成，通过对抗训练生成逼真的数据。",
                        "GAN,生成对抗网络,图像生成,对抗训练,深度生成模型",
                        "2022"
                }
        };

        // 主题2: 自然语言处理与大模型
        String[][] topic2Papers = {
                {
                        "BERT模型在文本分类任务中的应用",
                        "BERT作为预训练语言模型的代表，在多项NLP任务中取得了突破。",
                        "BERT,文本分类,自然语言处理,预训练模型,情感分析",
                        "2019"
                },
                {
                        "大语言模型的发展与挑战",
                        "随着GPT系列模型的推出，大语言模型(LLM)成为研究热点。",
                        "大语言模型,LLM,GPT,自然语言生成,幻觉问题",
                        "2021"
                },
                {
                        "基于提示学习的少样本文本分类方法",
                        "提示学习通过设计合适的提示模板，使预训练语言模型能够更好地适应下游任务。",
                        "提示学习,少样本学习,预训练语言模型,文本分类,Prompt",
                        "2023"
                }
        };

        // 主题3: 计算机视觉与多模态
        String[][] topic3Papers = {
                {
                        "YOLOv8目标检测算法分析与改进",
                        "YOLO系列算法是目标检测领域的重要方法。本文分析了YOLOv8的网络结构和训练策略。",
                        "YOLO,目标检测,计算机视觉,小目标检测,卷积神经网络",
                        "2018"
                },
                {
                        "多模态视觉语言预训练模型研究",
                        "多模态预训练模型如CLIP、ALIGN等通过对比学习对齐图像和文本表示。",
                        "多模态,视觉语言预训练,CLIP,对比学习,跨模态检索",
                        "2021"
                },
                {
                        "医学图像分割中的深度学习方法",
                        "医学图像分割在临床诊断中具有重要意义。本文综述了U-Net及其变体。",
                        "医学图像分割,U-Net,深度学习,医学影像,语义分割",
                        "2023"
                }
        };

        // 主题4: 强化学习与智能体
        String[][] topic4Papers = {
                {
                        "深度强化学习在游戏AI中的应用",
                        "深度强化学习在Atari游戏和围棋等复杂任务中取得了超越人类的表现。",
                        "深度强化学习,游戏AI,DQN,PPO,多智能体",
                        "2017"
                },
                {
                        "多智能体强化学习研究综述",
                        "多智能体系统在实际应用中广泛存在，多智能体强化学习面临着非平稳环境等挑战。",
                        "多智能体强化学习,MARL,协作,竞争,信用分配",
                        "2020"
                },
                {
                        "基于强化学习的自动驾驶决策系统",
                        "自动驾驶决策系统需要在复杂环境中做出安全高效的决策。",
                        "自动驾驶,决策系统,强化学习,安全强化学习,奖励设计",
                        "2022"
                }
        };

        // 主题5: 图神经网络与知识图谱
        String[][] topic5Papers = {
                {
                        "图神经网络在推荐系统中的应用",
                        "图神经网络能够有效处理图结构数据，在推荐系统中用于建模用户-物品交互关系。",
                        "图神经网络,推荐系统,协同过滤,GCN,知识图谱",
                        "2019"
                },
                {
                        "知识图谱补全技术研究",
                        "知识图谱通常是不完整的，知识图谱补全旨在预测缺失的链接。",
                        "知识图谱,链接预测,知识图谱补全,TransE,图神经网络",
                        "2021"
                },
                {
                        "图注意力网络的原理与应用",
                        "图注意力网络(GAT)通过引入注意力机制来学习节点间的权重关系。",
                        "图注意力网络,GAT,注意力机制,图神经网络,节点分类",
                        "2023"
                }
        };

        // 主题6: AI安全与可信计算
        String[][] topic6Papers = {
                {
                        "对抗样本攻击与防御方法研究",
                        "深度学习模型容易受到对抗样本的攻击，本文研究了FGSM、PGD等攻击方法。",
                        "对抗攻击,对抗防御,鲁棒性,FGSM,PGD",
                        "2018"
                },
                {
                        "联邦学习中的隐私保护技术",
                        "联邦学习能够在保护数据隐私的前提下进行分布式训练。",
                        "联邦学习,隐私保护,差分隐私,同态加密,安全多方计算",
                        "2020"
                },
                {
                        "可解释人工智能方法综述",
                        "随着AI系统的广泛应用，模型的可解释性变得至关重要。",
                        "可解释AI,XAI,模型解释,LIME,SHAP,注意力可视化",
                        "2022"
                }
        };

        // 主题7: 分布式与边缘计算
        String[][] topic7Papers = {
                {
                        "联邦学习在边缘计算中的应用",
                        "联邦学习能够在不共享原始数据的情况下协同训练模型，适合边缘计算场景。",
                        "联邦学习,边缘计算,分布式训练,隐私保护,通信效率",
                        "2019"
                },
                {
                        "分布式深度学习训练优化",
                        "大规模深度学习训练需要分布式系统的支持。本文研究了数据并行、模型并行等策略。",
                        "分布式训练,数据并行,模型并行,梯度压缩,通信优化",
                        "2021"
                },
                {
                        "云边端协同计算架构研究",
                        "云边端协同计算通过将计算任务分层卸载，降低延迟和带宽消耗。",
                        "边缘计算,云边协同,任务卸载,资源调度,计算迁移",
                        "2023"
                }
        };

        // 主题8: 软件工程与智能化开发
        String[][] topic8Papers = {
                {
                        "基于大语言模型的代码生成技术",
                        "大语言模型在代码生成、程序合成等任务中展现出强大能力。",
                        "代码生成,大语言模型,程序合成,Codex,CodeGen",
                        "2020"
                },
                {
                        "智能化的软件缺陷检测方法",
                        "软件缺陷检测是保证软件质量的关键。本文研究了基于深度学习的缺陷预测方法。",
                        "软件缺陷检测,缺陷预测,深度学习,持续集成,静态分析",
                        "2022"
                },
                {
                        "DevOps实践与工具链研究",
                        "DevOps强调开发与运维的协作，通过自动化工具链实现持续交付。",
                        "DevOps,CI/CD,持续交付,自动化测试,基础设施即代码",
                        "2024"
                }
        };

        // 将所有论文添加到列表
        List<String[][]> allTopics = Arrays.asList(
                topic1Papers, topic2Papers, topic3Papers, topic4Papers,
                topic5Papers, topic6Papers, topic7Papers, topic8Papers
        );

        for (String[][] topicPapers : allTopics) {
            for (String[] paperData : topicPapers) {
                papers.add(createPaper(
                        paperData[0],
                        paperData[1],
                        paperData[2],
                        Integer.parseInt(paperData[3])
                ));
            }
        }

        return papers;
    }

    /**
     * 创建论文对象
     */
    private static Paper createPaper(String title, String abstractText, String keywords, int year) {
        Paper paper = new Paper();
        paper.setTitle(title);
        paper.setAbstractText(abstractText);
        paper.setKeywords(keywords);
        paper.setYear(year);
        paper.setAuthors("作者" + year);
        paper.setSource("测试数据");
        paper.setCitations(10 + (2024 - year) * 5); // 模拟引用数
        return paper;
    }
}