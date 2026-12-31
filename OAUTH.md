# OAuth integrado ao Django

> Registro histórico do planejamento inicial. Consulte a [documentação da versão implementada](docs/oauth.md) para usar a biblioteca.

**Objetivo** — um projeto com contas Django deve conseguir oferecer “Conectar” sem contratar um serviço externo ou escrever views OAuth. A biblioteca cuida do provedor e das telas. O projeto continua responsável por quem pode acessar os dados.

## Instalação proposta

Os nomes do pacote e do instalador são provisórios. Estes comandos descrevem a experiência que queremos implementar.

```sh
pip install "django-easymcp[oauth]"
django-easymcp init --oauth --url https://loja.com/mcp
python manage.py migrate
```

O instalador é um comando do pacote para funcionar antes da inclusão em `INSTALLED_APPS`. Ele identifica o projeto a partir de `manage.py`, pede a seleção dos clientes permitidos e mostra as alterações. Ao repetir, deve preservar os ajustes do desenvolvedor. Para configurações divididas ou dinâmicas, gera instruções específicas em vez de adivinhar onde escrever.

### O que o instalador deixa no projeto

1. **Configuração.** Inclui `django_easymcp` e `oauth2_provider`, configura a URL pública por ambiente e gera as opções OAuth. Se já houver um provedor, sinaliza o conflito antes de alterar o projeto. [Instalação do Toolkit](https://django-oauth-toolkit.readthedocs.io/en/stable/install.html).
2. **Servidor.** Cria ou adapta `config/mcp.py` com `mcp = MCP("Loja", auth="oauth")`. Não registra automaticamente models, views ou ações.
3. **Rotas.** Adiciona `mcp.urlpatterns()` à raiz do projeto antes de rotas genéricas. Publica `/mcp`, as rotas necessárias em `/oauth/` e os metadados de recurso e servidor em `/.well-known/`. Para o exemplo, o desafio HTTP 401 aponta para `/.well-known/oauth-protected-resource/mcp`. [Descoberta do recurso](https://django-oauth-toolkit.readthedocs.io/en/stable/protected_resource_metadata.html) e [do provedor](https://django-oauth-toolkit.readthedocs.io/en/stable/oauth2_server_metadata.html).
4. **Interface.** Fornece login opcional, consentimento e uma página “Aplicativos conectados” para revogar o acesso. As telas vêm no pacote, com templates Django substituíveis. [Templates do Toolkit](https://django-oauth-toolkit.readthedocs.io/en/stable/templates.html).
5. **Verificação.** Integra ao `manage.py check` validações de URL, sessão, autenticação, templates, conflitos de rotas e política de cadastro de clientes. Em produção, verificar HTTPS e o domínio público configurado, inclusive atrás de um proxy.

## Experiência de quem conecta

1. A pessoa informa `https://loja.com/mcp` ao assistente compatível e escolhe conectar.
2. O navegador abre a loja. Se a sessão já estiver ativa, o usuário segue direto ao consentimento. Caso contrário, ele faz login no próprio site.
3. A página mostra o aplicativo solicitante, sua origem, a conta, a empresa quando aplicável e as operações solicitadas. O usuário escolhe **Autorizar** ou **Recusar**.
4. Se autorizado, o cliente troca o código por um token destinado ao MCP. O servidor verifica escopos e permissões a cada execução.
5. O usuário pode encerrar a conexão. A revogação deve invalidar o acesso vigente e impedir futuras renovações daquela conexão.

### Exemplo de consentimento

> **Permitir que Assistente Demo consulte seus pedidos?**
>
> Aplicativo de client.example.org · Conta de Ana · Loja Centro
>
> O aplicativo poderá listar seus pedidos e consultar os detalhes de cada um. Este acesso não permite criar, alterar ou cancelar pedidos.
>
> **Recusar** · **Autorizar consulta**

O pacote fornece o visual padrão. A marca pode ser ajustada em `templates/django_easymcp/oauth/base.html`. Para mudar o conteúdo, o projeto pode sobrescrever `authorize.html` no mesmo diretório, preservando os campos de segurança, os escopos e as duas decisões.

## Decisões de implementação

1. **Base.** Usar [Django OAuth Toolkit](https://django-oauth-toolkit.readthedocs.io/en/stable/) como dependência opcional. O banco, as contas e o processo web continuam no projeto Django. O provedor precisa de tabelas próprias, criadas pelas migrações.
2. **Login.** Respeitar o login e as etapas de segurança existentes, inclusive SSO e segundo fator. Para APIs sem página de login, oferecer uma tela com [LoginView do Django](https://docs.djangoproject.com/en/5.2/topics/auth/default/#django.contrib.auth.views.LoginView) quando o backend permitir login por formulário. Projetos que só validam credenciais externas precisam integrar o provedor real. Nunca abrir um caminho alternativo que dispense o segundo fator.
3. **Cadastro do aplicativo.** Para clientes compatíveis, aceitar documentos de identificação do cliente (CIMD) de origens aprovadas, usando a validação de metadados do Toolkit. Para outros, oferecer pré-cadastro com retorno exato e, quando indispensável, registro dinâmico controlado. A compatibilidade depende do cliente. [Cadastro no MCP](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization) e [configuração CIMD](https://django-oauth-toolkit.readthedocs.io/en/stable/cimd.html).
4. **Tokens.** Exigir Authorization Code com PKCE S256 e endereços de retorno validados. Vincular o token ao recurso MCP exato, rejeitando destinatário ausente ou incorreto. Adotar tokens de curta duração, rotação de renovação e proteção contra reutilização. [Configuração de segurança do Toolkit](https://django-oauth-toolkit.readthedocs.io/en/stable/security.html).
5. **Acesso ao DRF.** Habilitar inicialmente apenas consultas explicitamente registradas. Uma operação exige o escopo consentido e todas as permissões da API. O adaptador interno deve estabelecer a identidade de forma compatível com a ação e respeitar a empresa ativa. Se a rota exigir uma credencial incompatível, bloquear a operação. Manter a autenticação das demais rotas intacta. O token OAuth do MCP não deve ser enviado a outras APIs.

## O que foi testado

Em um Django 5.2.20 temporário com SQLite em memória, Django OAuth Toolkit 3.4.2 e uma rota DRF de teste, passaram 12 verificações com aplicativo pré-cadastrado. Elas cobriram descoberta, redirecionamento ao login, autenticação Django, consentimento de leitura, recusa, autorização, troca do código com PKCE, identidade no DRF, renovação e revogação do token de acesso.

Uma segunda execução passou nas mesmas verificações e em uma adicional para cadastro automático via CIMD. O documento do cliente era uma simulação local. Os testes não usaram um assistente externo. Ainda falta testar o instalador, o transporte MCP, a obtenção de metadados reais, o encerramento completo da conexão e o acesso a uma ação DRF preexistente.

**Próxima prova** — instalar em um projeto Django com login e sem OAuth, conectar um cliente MCP real, consultar apenas os pedidos do usuário e revogar a conexão. Estimativa de 2 a 4 dias de desenvolvimento para essa prova, incluindo uma versão inicial do instalador.
