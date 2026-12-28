# glassbox-budget-read: lets one scheduled workflow in the owner's bagel.stream
# repository read this project's two budgets and the AWS credits left for a
# private page (owner, 2026-12-28). It is the only role here that another repository can assume.
#
# The subject is that repository's immutable prefix plus its main branch, so a
# pull request, another branch or a job in a GitHub environment is refused. The
# workflow condition narrows it to one file on main, so no other workflow there
# can use the role. Unlike the roles for this repository there is no
# environment to name, which is why job_workflow_ref is used here although it
# carries the mutable owner and repository names (infra/CI.md "Release role
# trust"): renaming the repository or the file stops the access until this
# changes, and never widens it.
data "aws_iam_policy_document" "budget_read_trust" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [aws_iam_openid_connect_provider.github.arn]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values   = ["repo:hacka-tron@14956857/bagel.stream@1493563545:ref:refs/heads/main"]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:job_workflow_ref"
      values   = ["hacka-tron/bagel.stream/.github/workflows/cloud-budgets.yml@refs/heads/main"]
    }
  }
}

resource "aws_iam_role" "budget_read" {
  name                 = "glassbox-budget-read"
  assume_role_policy   = data.aws_iam_policy_document.budget_read_trust.json
  max_session_duration = 3600 # the shortest maximum AWS allows
}

# The budgets are defined in infra/modules/compute/budget.tf. ViewBudget is the
# narrowest action for DescribeBudget. It also covers these two budgets' spend
# history, alert thresholds and alert addresses.
data "aws_iam_policy_document" "budget_read" {
  statement {
    sid     = "ViewTwoBudgets"
    effect  = "Allow"
    actions = ["budgets:ViewBudget"]
    resources = [
      "arn:aws:budgets::${var.aws_account_id}:budget/glassbox-monthly-cost",
      "arn:aws:budgets::${var.aws_account_id}:budget/glassbox-bedrock-answers",
    ]
  }

  # The credits left on the account (hacka-tron/bagel.stream#27). AWS defines no
  # resource type for this read-only action, so "*" is its narrowest form.
  # The reply also carries the account number and the plan's type, status and end
  # date, so the workflow must keep only the fields it shows.
  statement {
    sid       = "ReadCreditsLeft"
    effect    = "Allow"
    actions   = ["freetier:GetAccountPlanState"]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "budget_read" {
  name   = "glassbox-budget-read"
  role   = aws_iam_role.budget_read.id
  policy = data.aws_iam_policy_document.budget_read.json
}
